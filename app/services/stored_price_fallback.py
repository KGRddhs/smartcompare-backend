"""SV0 STORED PRICE: a stored local price when the live search finds none.

Switch: ``ENABLE_SV0_STORED_PRICE`` (default OFF, the house boolean idiom, read PER
CALL as the first statement of :func:`fill_missing_prices`). Off returns before any
other work: no import, no clock, no log, no read.

SV0-MKT: ``ENABLE_SV0_MARKET_BOUND`` (default OFF, the same idiom, read PER CALL and only
where the shop bound would refuse a slot, so never with the main switch off). On, a slot
whose shops of every market are more than the bound keeps only the shops of the served
market before the hosts are counted: a shop with an offer in market BH and currency BHD
whose shop row names BH or is missing (a doubt counts against the bound). A kept shop keeps
all its offers, its rows of other markets too. No such shop left refuses ``market``; the
shop read reaching its row bound refuses ``too_many``; more than the bound kept refuses
``too_many`` as before. Within the bound the step is unchanged and the switch is not read.

SV0-EARLY: ``ENABLE_SV0_EARLY_READ`` (default OFF, the same idiom, read once per compare and
only with the main switch on). On, :func:`begin_early_read` starts the read of each typed slot
beside the live search: one worker thread per slot, under a bound of its own, on a service-role
connection of its own. Who gets a stored price is still decided at the step, after the live
search, by the same preparation; only the read is replaced, and only by an answer to the same
question (the text asked, the full name and the category are equal). A finished answer counts at
once; a running one is waited for like the step's own read, unless it is older than five seconds;
in every other case the step reads as before, also when the early read fails in that wait (in what
is left of the one bound). The two rules that know the live result (the shop of a hidden price) are
applied at the step, at their own place of the order. Off, nothing is started and the step is
called as before.

PRICE-LIFE: ``ENABLE_SV0_PRICE_LIFE`` (default OFF, the same idiom, read PER CALL and only where no
shop's price of at most seven days came through the offer rules). On, the same rows are then asked
once more with fourteen days as the age limit. No read is added and every rule stays; one comes on
top: an older price that is more than one and a half times away from any shop's price of at most seven
days is refused, and all of them are where two of those are so far from each other, also when none of
the younger ones could be shown itself: an older price settles no doubt and outvotes no younger one.
A slot that is filled without the switch is filled with the same price with it. The reason word of a
shown price older than seven days is ``served_old``.

PRICE-LOWEST: ``ENABLE_SV0_LOWEST_FIRST`` (two words, "dry" and "apply"; absent or any other word,
"true" too: off; read PER CALL and only where a shop's price came through the offer rules). Off, the price read
last is shown or, where one of the last three checks refuses it (the shop of the live result, the
stored title's size, the display check), none. "apply": the prices read at most 60 hours before the
newest one that came through go first, the lowest at the top; the others follow, the lowest at the
top; and the first one that no check refuses is shown. A price that one of these checks refuses settles
no doubt between two others: the rule against far prices is then asked again without it, and a price
that is too far from the rest is passed over too, unless it is the one that is shown without the switch.
That one is asked too where the older prices of OLD-WITNESS, or those that only warn (CK2b-P2-6), have held
back the price read last before it: they settle no doubt for the next one either.
No check opens the longer look of PRICE-LIFE: it is taken, as before, where no younger price came through
the offer rules. An early read hands over the whole order, and the step picks from it with the live
result. "dry": the price of today is shown, and a line of numbers says what "apply" would change; "apply"
writes the same line of what it changed. A fault in the order is named in one line, and the price of today
is shown, also out of an early read. No word adds a read; the offer rules run once more only where such older
prices or the store key had a say. The lowest of
several prices is the first to be a smaller bottle or a tester that no word tells apart: "apply" is meant
for a service on which the other checks against those are on.

OLD-WITNESS: ``ENABLE_SV0_OLD_WITNESS`` (default OFF, the same idiom, read PER CALL and only where the
newest price of the bottle at a shop is older than seven days). On, such a price of at most fourteen days
speaks against the younger ones, unless the shop itself was read since: then it is known to be over. A
price then has to stand in the rule against far prices twice: among the prices of at most seven days, as
before, and once more with these older ones beside them. So an older price only holds a younger one back:
it settles no doubt between two of them and is not shown for it. In its place another shop's younger price
can be shown, also a higher one, and also where a last check gave none. Where the older ones hold back all that
would be shown, the word is ``far_price`` and PRICE-LIFE's longer look is not taken; that look itself
stays as it is. No read is added.

CK2b-P2-6: ``ENABLE_KB_KEY_SERVE`` (``dry``, ``apply`` or ``apply_silent``; default and any other word:
off; read per compare and only with the main switch on). The step compares a question with the stored
titles by the word lists below; this switch has them compared by the rules of the store key
(``stored_price_key``). Off, that module is not loaded and nothing is read, logged or answered otherwise
than before.

- ``apply``: the store key's reading says which stored product and which address answer the question. Only
  listings that state all that was asked answer. Those that say no more than that go first. Only where none
  of them has a price, also no older one, and none of their prices contradict each other, those of other
  shops are asked that say "unisex" besides: to a question that names no gender, and while no listing of the
  perfume in the asked strength, or without one, says men or women. A price whose address leaves out the
  gender that was asked for is not shown: it speaks against others and settles no doubt between two of them.
  A price which says that its listing is a pack, although no word does, is held
  back: size and price are the same whole multiple of a smaller size's, of the same perfume at the same
  shop. Which of the others is shown is decided as without this switch, with one question more: where the one
  read last is that only because the prices that warn, or older ones, held back another, the rule against far
  prices is asked again without those that one of the last checks refuses (see PRICE-LOWEST). A question that
  the key has no words for, a house that it leaves open and a fault of the reading or of the steps by it keep
  the word lists.
- ``apply_silent``: as ``apply``. Then, on the same two conditions, the silent listings of other shops are
  asked: those that leave out the gender, and after them those that leave out the strength. Such a price has
  a word of its own, ``served_silent``.
- ``dry``: the step answers as before. After its last write a thread of its own judges the same question
  once more, as ``apply_silent`` would, for one line of fixed words and numbers, in which 0 and 1 at
  ``unsaid`` are what ``apply`` would show. Such a count runs one at a time in the process, does not start
  beside two live reads, takes none of their places, has its own connection and 1.5 seconds for each bottle
  that it asks for, added up: two bottles share three. It changes nothing.

SV0-APOSTROPHE: ``ENABLE_SV0_APOSTROPHE`` (default OFF, the idiom of the first switch, read per question and
only where the store key reads it, so never while ``ENABLE_KB_KEY_SERVE`` is off). Shops write a name with a
straight apostrophe, a curly one, a page code or none, and phones type the curly one. The store key reads all
of them alike, the search before it does not. On, each of them is the straight one, in the question and in the
stored brands and titles, and the search asks for the part of a word that every spelling holds: "ember" for
"l'ember" and for "lember". A question in which that part of a search word has fewer than three letters or digits
is read as without this switch. Where the search matches too many products ("homme" does), it asks for the words as
they are, and by the id also for that part with the typed house. What the store then says of the perfume counts as
before, also a doubt that a listing in another spelling brings. After a refusal that says nothing of the perfume
the slot is judged once more as without this switch: too many products or shops, a question that the key has no
words for, a house or parsed fields that do not fit the text read so. So it is where a text reads otherwise, or the
wider words alone find a product, and the store key finds two houses: a second house that the word lists find too
stands, and any other answer of theirs is the one without this switch. Three more refusals lead to a second look by
such a reading. The last checks refuse the price (the shop of the live result, another size in the stored title, the
display check): that speaks of one listing, and another may answer; but where the order of PRICE-LOWEST has passed
over a price as too far from the others, that doubt stands. The name beside the house is too short, and it is made only
of words that the question has with one sign and not as it was typed. And no product fits where the wider words
matched too many and the question reads otherwise than it was typed. An early read does not know the live result:
where one of the last checks refuses at the step what its first look by such a reading has found, and no such doubt
stands, the step reads itself. No second look goes by the wider words, and none follows the second but the one after a
fault of the reading by the store key. A price is shown with the title that the shop wrote.

What it does. For a Bahrain fragrance comparison, ONE step after the fairness
reconcile and the two pre-scoring guards (and before scoring and any yield) looks
at each product slot whose price the user would NOT see, decided by the builder's
own display predicate on a deep copy, and fills it with a price read from the
store, only when every rule below holds. A wrong price is worse than no price:
every doubt refuses, and every fault leaves the inputs exactly as they were.

The rules, in order (each refusal has one fixed reason word, logged as a count):

* eligibility: a dict product without the camera mark; region bahrain, category
  fragrances; the price is not shown (not a dict; a pend of the pre-scoring guard
  other than out of stock, or of the region guard; with ``ENABLE_SV0_SIZE_PEND``
  on, SV0b, the fairness reconcile's size pend; or a dict the builder's predicate
  hides). A shown price is never touched, converted or not. SV0c: a size pend whose
  stash (``_size_pend_hidden``, kept by the price service's size pend under its own
  switch) says the hidden listing was out of stock at the typed size refuses the stored
  offer of that exact shop (``live_refused_same_shop``); with no shop known the slot is
  refused (``live_out_of_stock``).
* the user's own text (the explicit pair, an explicit dict's name, a clean half of
  the query, else the whole query) gives exactly one size, one concentration and
  an audience; a parsed size or concentration must agree with it.
* the match: a stored row fits when its name core EQUALS the asked core, its
  concentration column and title agree, the audience agrees on every side, no
  pack word the user did not type, no counterfeit word and no other known house
  in the title. Named houses come only from the user's text (rule (a)); the
  no-house case needs one house group that is a known house (rule (d)), named by
  the title, the offer's address or the house's own shop (rule (c)), and a core
  of two words unless the one-word rules hold. The slot's own parsed fields must
  be the product of its text (rule (f)); the model's text never decides alone
  (rule (e)).
* the offer: the shop's newest walk only, not left the feed, BH and BHD, a known
  rung, in stock, seen within 7 days (PRICE-LIFE: 14) and not before the not-before time, a live
  shop with terms allowed and not denied, a sane amount, the offer's own address
  agreeing with the product, one amount per shop, no far price between shops,
  and the builder's predicate showing the filled price.

The read: one worker thread under one bound, only with an eligible slot, through
the service-role client; reads only; no request to any shop or other host, no
HTTP client, and an offer's address is never opened. A timed-out thread cannot be
cancelled, so at most two reads run at once in the process (and at most two early ones).

Logging: one INFO line ``[SV0] slots=<n> served=<n> r0=<reason> r1=<reason>
ms=<int>`` per compare with an eligible slot, and one WARNING ``[SV0] read failed:
<type name>`` on a fault. Reasons are fixed words; no product, brand, host,
address, amount or query is ever logged. No ERROR line. SV0-EARLY: one INFO line
``[SV0E] started=<n> used=<n> unused=<n> late=<n> other=<n> full=<n> fault=<n>`` per compare
that wanted an early read and reached the step (late: still running; other: the step asked another
question; full: no place was free, so not started), and one WARNING ``[SV0E] read failed: <type
name>`` per fault. A compare that ends before the step leaves no line. PRICE-LOWEST, both words: one
INFO line ``[SV0L] changed=<0 or 1> drop=<n> gained=<0 or 1> late=<n> lost=<0 or 1>`` per slot where a price
came through the offer rules (changed: "apply" shows another price; drop: how much lower it is, in whole
steps of ten percent, and below zero how much dearer; gained: it shows one where today shows none; late: the
prices it passed over; lost: it shows none where today shows one),
and one WARNING ``[SV0L] not counted: <type name>`` on a fault of the count, ``[SV0L] not ordered: <type
name>`` on one of the order, ``[SV0L] not asked twice: <type name>`` on one of the second question by the
store key (the price then stands as it came). While the store key counts (``dry``), its thread can write these
three warnings too, and with SV0-APOSTROPHE the one of a failed reading (below) for a fault in the question, and no
line of numbers of the order. CK2b-P2-6, ``dry``: one
INFO line ``[SV0K] r0=<reason> k0=<reason> same0=<1|0|-> unsaid0=<0|1|2|3|-> r1= k1= same1= unsaid1=
gender_not_asked=<n> address_silent=<n> strength_by_gender=<n> pack_price=<n> pack_unread=<n>
fault=<type name|-> ms=<int> twice0=<-|kept|hidden> twice1=`` per compare with something to count (r: the word
lists' reason; k: the store key's; same: shop and price are the same; unsaid: the price's listing says what was
asked, says "unisex" besides, leaves out the gender, leaves out the strength; then the rows, addresses and
prices that were held back; twice: the second question by the store key has kept or hidden the price that is shown
without PRICE-LOWEST, or it was not asked, or something else refuses the price, or the count did not end; with
PRICE-LOWEST at "apply" the order asks it: hidden where it has come to that price and passed it over as too far,
kept where it shows that price). The other two words: one WARNING ``[SV0K] reading failed: <type name>`` where
the word lists had to answer for it, or where the look at the packs failed and no price is shown; and one line
``[SV0K] refused: <pack_price|pack_unread>`` for each price that was held back as a pack's; one line
``[SV0K] refused: asked_twice`` for each slot that shows no price and whose price that second question hides, also
where the order picks (where it shows another price in its place there is none); and one line
``[SV0K] shown: unsaid=<1|2|3>`` for each shown price whose listing does not say just what was asked (as above).
SV0-APOSTROPHE, with each of the three words: one line ``[SV0K] again: <reason>`` for each slot whose answer came
from a second look: the refusal that led to it. A fault of it is a failed reading, and the question goes on as typed.

Seams for tests: ``_now``, ``_monotonic``, ``_admin_client``, ``_early_client``, ``_read_store``;
``SV0_PLACE_WORDS`` and ``SV0_EXTRA_HOUSES`` are read at call time.
"""
from __future__ import annotations

import asyncio
import contextlib
import contextvars
import copy
import logging
import math
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Collection, Dict, FrozenSet, Iterator, List, Optional, Sequence, Tuple
from urllib.parse import urlsplit

logger = logging.getLogger(__name__)

#: what the rule against far prices asks: the price of each shop that speaks of the bottle; in the
#: longer look of PRICE-LIFE its price of at most seven days; OLD-WITNESS: before that look the older
#: prices that only speak against the others; CK2b-P2-6: the prices that only warn, and the older ones of these
Voices = Tuple[Dict[str, float], Dict[str, float], Dict[str, float], Dict[str, float], Dict[str, float]]
#: what the order of PRICE-LOWEST hands on, see _tried
Tried = Tuple[List[Tuple[str, float, Any, str]], str, Voices, str, bool]

# --------------------------------------------------------------------------- the switch
SV0_SWITCH = "ENABLE_SV0_STORED_PRICE"
_TRUTHY = ("true", "1", "yes", "on")
#: SV0b: a pend of the fairness reconcile for a size mismatch may get a stored price at the
#: typed size (default OFF; read per call, only where the eligibility reaches that pend).
SV0_SIZE_PEND_SWITCH = "ENABLE_SV0_SIZE_PEND"
#: SV0-MKT: over the shop bound only the served market's shops are counted (default OFF;
#: read per call, only where the shop bound would refuse a slot).
SV0_MARKET_BOUND_SWITCH = "ENABLE_SV0_MARKET_BOUND"
#: SV0-EARLY: the read of the typed slots starts beside the live search (default OFF; read once
#: per compare, only with the main switch on).
SV0_EARLY_READ_SWITCH = "ENABLE_SV0_EARLY_READ"
#: PRICE-LIFE: where no price of at most seven days came through, one of at most fourteen days may
#: (default OFF; read per call, only there).
SV0_PRICE_LIFE_SWITCH = "ENABLE_SV0_PRICE_LIFE"
#: PRICE-LOWEST: the lowest of the prices read lately goes first ("dry" or "apply"; default and any
#: other word: off; read per call, only where a shop's price came through).
SV0_LOWEST_SWITCH = "ENABLE_SV0_LOWEST_FIRST"
SV0_LOWEST_DRY = "dry"
SV0_LOWEST_APPLY = "apply"
#: OLD-WITNESS: a shop's price of more than seven and at most fourteen days may speak against the younger
#: ones (default OFF; read per call, only where a shop's newest price of the bottle is that old).
SV0_OLD_WITNESS_SWITCH = "ENABLE_SV0_OLD_WITNESS"
#: CK2b-P2-6: the stored titles are read by the store key: "apply" answers by it, from listings that
#: state all that was asked; "apply_silent" also from those that leave something out; "dry" only counts;
#: any other word is off (read per compare, only with the main switch on).
SV0_KEY_SWITCH = "ENABLE_KB_KEY_SERVE"
SV0_KEY_DRY = "dry"
SV0_KEY_APPLY = "apply"
SV0_KEY_SILENT = "apply_silent"
#: SV0-APOSTROPHE: a name is found with whatever apostrophe it was typed or stored, also with none (default
#: OFF; read per question, only where the store key reads it).
SV0_APOSTROPHE_SWITCH = "ENABLE_SV0_APOSTROPHE"

# --------------------------------------------------------------------------- the relations
SV0_PRODUCTS_TABLE = "kb_products"
SV0_VARIANTS_TABLE = "kb_variants"
SV0_OFFERS_TABLE = "kb_offers"
SV0_MERCHANTS_TABLE = "kb_merchants"

SV0_PRODUCT_COLUMNS = "id,brand,name,concentration,audience"
SV0_VARIANT_COLUMNS = "id,product_id,concentration,size_ml"
SV0_OFFER_COLUMNS = (
    "id,variant_id,merchant_id,market,amount,observed_currency,evidence_rung,size_ml,"
    "list_vs_sale,in_stock,first_seen,last_seen,captured_at,canonical_url"
)
SV0_MERCHANT_COLUMNS = "host,country,currency_hint,status,deny,tos"
SV0_SEEN_COLUMN = "last_seen"

# --------------------------------------------------------------------------- the numbers
#: Rows written before this minute were sized under the older joined-title rule.
SV0_NOT_BEFORE = datetime(2026, 12, 8, 20, 3, 0, tzinfo=timezone.utc)
#: One shop's walk: rows of a shop within this window of its newest row.
SV0_WALK_WINDOW_SECONDS = 21600
#: The genuine-price age limit (7 days).
SV0_MAX_AGE_SECONDS = 7 * 86400
#: PRICE-LIFE: the age limit of the second asking (14 days).
SV0_LONG_AGE_SECONDS = 14 * 86400
#: PRICE-LOWEST: a price read at most this long before the bottle's newest one counts as read lately.
SV0_LATELY_SECONDS = 60 * 3600
#: A last_seen later than now plus this is a future date.
SV0_FUTURE_SKEW_SECONDS = 300
#: The largest sane amount in the region's currency.
SV0_MAX_BHD = 2000.0
#: The far-price ratio between shops.
SV0_FAR_RATIO = 1.5
#: The one bound on the read.
SV0_TIMEOUT_SECONDS = 1.5
#: With a deadline, the read runs only with at least this much left.
SV0_MIN_RESIDUAL_SECONDS = 1.5
#: Reads in flight in the process at most.
SV0_MAX_INFLIGHT = 2
#: SV0-EARLY: early reads (one per slot) in flight in the process at most, beside the step's own.
SV0_MAX_EARLY_INFLIGHT = 2
#: SV0-EARLY: an early read still running this long after its start is not waited for.
SV0_EARLY_MAX_AGE_SECONDS = 5.0
#: CK2b-P2-6: the time limit of a count (dry) for each bottle that it asks for. The step's own read has as
#: much for both, but with SV0-EARLY each bottle has a read of its own.
SV0_COUNT_SECONDS = 1.5
#: Shops per slot at most.
SV0_MAX_SHOPS = 5
#: Row bounds of the read (reaching a bound is an overflow: refused).
SV0_PRODUCT_ROWS_LIMIT = 51
SV0_VARIANT_ROWS_LIMIT = 200
SV0_OFFER_ROWS_LIMIT = 501
SV0_MERCHANT_ROWS_LIMIT = 100
#: Offers older than this are never read.
SV0_OFFER_LOOKBACK_DAYS = 30
#: A filter token has at least this many characters.
SV0_MIN_FILTER_CHARS = 4
#: The asked core holds at least one token of this many characters.
SV0_MIN_CORE_CHARS = 3
#: SV0-APOSTROPHE: a question gets the wider reading only where the part of each search word has at least this
#: many letters or digits.
SV0_MIN_PART_CHARS = 3

SV0_REGION = "bahrain"
SV0_CATEGORY = "fragrances"
SV0_MARKET = "BH"
SV0_CURRENCY = "BHD"
SV0_SOURCE_METHOD = "page_scrape"
SV0_CACHE_SOURCE = "kb"
SV0_RUNGS: FrozenSet[str] = frozenset({"platform_api", "expected_missing", "page_evidence"})
SV0_HINTED_RUNG = "expected_missing"
SV0_PRESCORING_STASH = "_prescoring_showable_rejected"
#: Not-eligible slots whose refusal the line still reports (3a names them as refusals).
SV0_LOGGED_REFUSALS: FrozenSet[str] = frozenset({"live_out_of_stock", "guard_pended"})
SV0_REGION_STASH = "_region_guard_rejected"
#: SV0c: the size pend's stash of the hidden listing (the price service keeps it on the PRODUCT
#: dict under its own switch): {"in_stock": a bool or None, "host": the address's host or "",
#: "size_ml": the listing's own bottle size or None}.
SV0_SIZE_PEND_STASH = "_size_pend_hidden"

# --------------------------------------------------------------------------- the word lists
#: A brand tail after a spaced dash made only of these words is a place, not a house.
SV0_PLACE_WORDS: FrozenSet[str] = frozenset({
    "bahrain", "kuwait", "qatar", "oman", "uae", "emirates", "saudi", "arabia", "ksa",
    "dubai", "abu", "dhabi", "sharjah", "manama", "riyadh", "jeddah", "doha", "muscat",
    "paris", "london", "milano", "milan", "italia", "italy", "france", "uk", "usa", "india",
})
#: Known houses added to the app's own lists (empty in production; tests patch it).
SV0_EXTRA_HOUSES: Tuple[str, ...] = ()
#: Words that make a listing something other than the bottle the user asked for.
SV0_PACK_WORDS: FrozenSet[str] = frozenset({
    "set", "sets", "gift", "giftset", "coffret", "kit", "collection", "pack", "duo", "trio",
    "bundle", "tester", "testers", "refill", "refillable", "recharge", "sample", "samples",
    "vial", "decant", "travel", "mini", "minis", "miniature", "body", "lotion", "shower",
    "gel", "deodorant", "deo", "balm", "cream", "oil", "attar", "roll", "rollon", "mist",
    "hair", "unboxed", "dupe", "inspired", "clone", "alternative", "impression", "version",
    "type",
})
#: Words dropped from a name core.
SV0_PADDING_WORDS: FrozenSet[str] = frozenset({
    "eau", "de", "spray", "vaporisateur", "vapo", "natural", "perfume", "fragrance", "fl",
})
SV0_FOR_WORDS: FrozenSet[str] = frozenset({"pour", "for"})
SV0_MEN_EXTRA_WORDS: FrozenSet[str] = frozenset({"him", "gents"})
SV0_WOMEN_EXTRA_WORDS: FrozenSet[str] = frozenset({"her", "ladies"})
SV0_UNISEX_WORD = "unisex"

# --------------------------------------------------------------------------- reasons
R_SERVED = "served"
R_SERVED_OLD = "served_old"  # PRICE-LIFE: older than SV0_MAX_AGE_SECONDS
R_SERVED_SILENT = "served_silent"  # CK2b-P2-6: of any age, by a listing that leaves something out
R_ONLY_SILENT = "only_silent"  # CK2b-P2-6: "apply" has no other listing
#: SV0-APOSTROPHE: the key has no words for the question, or finds two houses by the wider words; never a
#: slot's answer
R_KEY_OPEN = "key_open"
R_SHOWN = "-"
#: SV0-APOSTROPHE: the refusals after which a slot is judged once more as without that switch: where only the
#: wider words find a product, and where a text reads otherwise. A second house that the word lists find too, or
#: a short name that another house has, is a doubt that stands. _judge_slot adds two words where they hold.
SV0_BY_WORDS: FrozenSet[str] = frozenset({"too_many", "raw_slot_mismatch", R_KEY_OPEN})
SV0_BY_TEXT: FrozenSet[str] = SV0_BY_WORDS | {
    "asked_core_not_typed", "house_disagrees", "house_not_known", "named_house_not_stored"}
#: SV0-APOSTROPHE: the words of the last checks. They speak of one listing and not of the perfume: after them a slot
#: is judged once more too, see _of_one_listing
SV0_OF_ONE: FrozenSet[str] = frozenset({"live_refused_same_shop", "title_size", "not_showable"})
#: SV0-APOSTROPHE: what a look leaves in its slot, taken out before the second one. "wider": the look was by a wider
#: reading, and a price came through the offer rules
SV0_MARKS: Tuple[str, ...] = ("said", "tried", "counted", "winner_host", "asked", "wider")
#: CK2b-P2-6: a slot that ends so has no answer that a count could be compared with.
SV0_NO_ANSWER: FrozenSet[str] = frozenset({"no_time", "busy", "timeout", "read_failed"})
#: CK2b-P2-6: what the store key held back, as the count's line gives it.
SV0_KEY_HELD: Tuple[str, ...] = ("gender_not_asked", "address_silent", "strength_by_gender", "pack_price",
                                 "pack_unread")

_WORD_RE = re.compile(r"[a-z0-9]+")
_SPACED_DASH_RE = re.compile("\\s[-\u2013]\\s")
_DIGITS_TAIL_RE = re.compile(r"-\d+$")
_VS_RE = re.compile(r" vs ", re.IGNORECASE)
#: SV0-APOSTROPHE: the signs that people and shops type for one, and the codes that a page writes for them
_APOSTROPHE_RE = re.compile("['`\u00b4\u02bb\u02bc\u2018\u2019\u201b\u2032\uff07]"
                            "|&(?:#(?:0*39|x0*27|821[67]|x201[89])|apos|[lr]squo);", re.IGNORECASE)
#: "Ember L'Eau de Parfum" states a strength: the letter in front is no part of the name
_L_STRENGTH_RE = re.compile(r"\bl'(?=(?:eau\s+de\s+(?:parfum|toilette|cologne)|ed[ptc])\b)", re.IGNORECASE)
#: a word typed with the sign inside, and the letters that a shop may part with a sign from the rest of a word
_SIGNED_RE = re.compile(r"(?<![^\W_])[^\W_]+(?:'[^\W_]+)+")
_PARTED_RE = re.compile(r"^[ldj](?=[aeiouhy])|s$")

_INFLIGHT: Dict[str, int] = {"n": 0}
_INFLIGHT_LOCK = threading.Lock()
_EARLY_INFLIGHT: Dict[str, int] = {"n": 0}
_EARLY_LOCK = threading.Lock()
_EARLY_CLIENT: Dict[str, Any] = {}
_EARLY_CLIENT_LOCK = threading.Lock()
#: CK2b-P2-6: the one place for a count in the process, beside the live reads' places.
_COUNT_PLACE = threading.Lock()


class _Refused(Exception):
    """A refusal inside the slot judge (carries the reason word only)."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class _KeyFault(Exception):
    """CK2b-P2-6: a fault of the reading by the store key (carries its type name only)."""


# --------------------------------------------------------------------------- switch and seams
def _switch_on() -> bool:
    """True iff the switch is truthy. Read PER CALL."""
    return os.getenv(SV0_SWITCH, "").strip().lower() in _TRUTHY


def _size_pend_on() -> bool:
    """SV0b: True iff the size pend switch is truthy. Read PER CALL, and only by the
    eligibility's size pend case (never with the main switch off)."""
    return os.getenv(SV0_SIZE_PEND_SWITCH, "").strip().lower() in _TRUTHY


def _market_bound_on() -> bool:
    """SV0-MKT: True iff the market bound switch is truthy. Read PER CALL, and only where the
    shop bound would refuse a slot (never with the main switch off)."""
    return os.getenv(SV0_MARKET_BOUND_SWITCH, "").strip().lower() in _TRUTHY


def _early_read_on() -> bool:
    """SV0-EARLY: True iff the early read's switch is truthy. Read once per compare, and never
    with the main switch off."""
    return os.getenv(SV0_EARLY_READ_SWITCH, "").strip().lower() in _TRUTHY


def _price_life_on() -> bool:
    """PRICE-LIFE: True iff the price life switch is truthy. Read PER CALL, and only where no
    shop's price came through the offer rules (never with the main switch off)."""
    return os.getenv(SV0_PRICE_LIFE_SWITCH, "").strip().lower() in _TRUTHY


def _old_witness_on() -> bool:
    """OLD-WITNESS: True iff the old witness switch is truthy. Read PER CALL, and only where a shop's
    newest price of the bottle is older than seven days (never with the main switch off)."""
    return os.getenv(SV0_OLD_WITNESS_SWITCH, "").strip().lower() in _TRUTHY


def _lowest_mode() -> str:
    """PRICE-LOWEST: "dry" or "apply"; every other word is off. Read PER CALL, and only where a
    shop's price came through the offer rules (never with the main switch off)."""
    return os.getenv(SV0_LOWEST_SWITCH, "").strip().lower()


def _key_mode() -> str:
    """CK2b-P2-6: "dry", "apply" or "apply_silent"; every other word is off. Never read with the main
    switch off. Read here and not in the module of the reading, which stays unloaded while it is off."""
    return os.getenv(SV0_KEY_SWITCH, "").strip().lower()


def _key_answers() -> str:
    """CK2b-P2-6: the switch's word where the store key answers, else ""."""
    mode = _key_mode()
    return mode if mode in (SV0_KEY_APPLY, SV0_KEY_SILENT) else ""


def _apostrophe_on() -> bool:
    """SV0-APOSTROPHE: True iff the switch is truthy. Read per question, and only where the store key reads
    it (never with the main switch off)."""
    return os.getenv(SV0_APOSTROPHE_SWITCH, "").strip().lower() in _TRUTHY


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _monotonic() -> float:
    return time.monotonic()


def _admin_client() -> Any:
    from app.services.database_service import get_admin_supabase_client

    return get_admin_supabase_client()


def _early_client() -> Any:
    """SV0-EARLY: the early reads' own service-role client, built once and in the worker, on the
    app's pooled transport (one connection per request). Without that transport the app's builder
    would hand back a client on one shared connection: then there is no early read."""
    with _EARLY_CLIENT_LOCK:
        if "client" not in _EARLY_CLIENT:
            from app.services import database_service

            if database_service.get_shared_httpx_client() is None:
                raise RuntimeError("no pooled transport")
            _EARLY_CLIENT["client"] = database_service._construct_admin_client(True)
        return _EARLY_CLIENT["client"]


def _ps() -> Any:
    from app.services import price_service

    return price_service


def _dh() -> Any:
    from app.services import deny_hosts

    return deny_hosts


# --------------------------------------------------------------------------- text tools
def _fold(ps: Any, text: Any) -> str:
    return ps._fold_identity(text) if isinstance(text, str) and text else ""


def _tokens(ps: Any, text: Any) -> Tuple[str, ...]:
    """TOKENS: the [a-z0-9] runs of the folded text (a spaced dash makes no token)."""
    return tuple(_WORD_RE.findall(_fold(ps, text)))


def _occurs(run: Sequence[str], seq: Sequence[str]) -> bool:
    """True iff ``run`` is a non-empty contiguous sub-list of ``seq``."""
    run, seq = tuple(run), tuple(seq)
    n = len(run)
    if n == 0 or n > len(seq):
        return False
    return any(seq[k:k + n] == run for k in range(len(seq) - n + 1))


def _sizes(ps: Any, text: Any) -> set:
    """SIZES: every millilitre size and every snapped fluid-ounce size in the text."""
    if not isinstance(text, str) or not text:
        return set()
    out = set()
    for value in ps._SIZE_ML_RE.findall(text):
        out.add(int(value))
    for value in ps._SIZE_OZ_RE.findall(text):
        try:
            out.add(int(ps._snap_to_standard_fragrance_size(float(value) * ps._ML_PER_FL_OZ)))
        except (TypeError, ValueError):
            out.add(-1)  # an unreadable size is a doubt: it never equals the asked size
    return out


def _conc_labels(ps: Any, text: Any) -> set:
    """Every concentration label the text states, most specific pattern first (each
    match is removed before the next pattern, so 'eau de parfum' is not also 'parfum')."""
    work = _fold(ps, text)
    out = set()
    if not work:
        return out
    for pattern, label in ps._CONCENTRATION_PATTERNS:
        if pattern.search(work):
            out.add(label)
            work = pattern.sub(" ", work)
    return out


def _aud(ps: Any, text: Any) -> str:
    """AUD: 'men', 'women', 'unisex', 'both' (more than one stated) or 'none'."""
    toks = set(_tokens(ps, text))
    stated = set()
    if toks & (set(ps._GENDER_MEN_TOKENS) | SV0_MEN_EXTRA_WORDS):
        stated.add("men")
    if toks & (set(ps._GENDER_WOMEN_TOKENS) | SV0_WOMEN_EXTRA_WORDS):
        stated.add("women")
    if SV0_UNISEX_WORD in toks:
        stated.add("unisex")
    if not stated:
        return "none"
    if len(stated) > 1:
        return "both"
    return stated.pop()


def _audience_words(ps: Any) -> FrozenSet[str]:
    return frozenset(set(ps._GENDER_MEN_TOKENS) | set(ps._GENDER_WOMEN_TOKENS) | SV0_MEN_EXTRA_WORDS
                     | SV0_WOMEN_EXTRA_WORDS | {SV0_UNISEX_WORD})


def _core(ps: Any, text: Any, runs: Sequence[Sequence[str]]) -> FrozenSet[str]:
    """CORE: drop the concentration phrases and the sizes; TOKENS; drop the FIRST
    contiguous occurrence of each given run; drop the audience, 'pour'/'for' and the
    padding words; the result as a set."""
    work = _fold(ps, text)
    for pattern, _label in ps._CONCENTRATION_PATTERNS:
        work = pattern.sub(" ", work)
    work = ps._SIZE_ML_RE.sub(" ", work)
    work = ps._SIZE_OZ_RE.sub(" ", work)
    toks = list(_WORD_RE.findall(work))
    for run in runs:
        run = tuple(run)
        n = len(run)
        if n == 0:
            continue
        for k in range(len(toks) - n + 1):
            if tuple(toks[k:k + n]) == run:
                del toks[k:k + n]
                break
    drop = _audience_words(ps) | SV0_FOR_WORDS | SV0_PADDING_WORDS
    return frozenset(t for t in toks if t not in drop)


def _name_words(ps: Any, text: Any) -> Tuple[str, ...]:
    """The user's NAME words in order: TOKENS after the concentration phrases and the sizes
    are dropped, without the audience words, 'for'/'pour', the padding words and the pack
    words. A stored brand names its row only through these words."""
    work = _fold(ps, text)
    for pattern, _label in ps._CONCENTRATION_PATTERNS:
        work = pattern.sub(" ", work)
    work = ps._SIZE_ML_RE.sub(" ", work)
    work = ps._SIZE_OZ_RE.sub(" ", work)
    drop = _audience_words(ps) | SV0_FOR_WORDS | SV0_PADDING_WORDS | SV0_PACK_WORDS
    return tuple(t for t in _WORD_RE.findall(work) if t not in drop)


def _known_runs(ps: Any) -> List[Tuple[str, ...]]:
    """KNOWN: the app's three house lists plus SV0_EXTRA_HOUSES, as token runs."""
    phrases = (list(ps.FRAGRANCE_BRAND_KEYWORDS) + list(ps.PREMIUM_FRAGRANCE_BRAND_KEYWORDS)
               + list(ps.BUDGET_FRAGRANCE_BRAND_KEYWORDS) + list(SV0_EXTRA_HOUSES))
    runs = {_tokens(ps, p) for p in phrases if isinstance(p, str)}
    return sorted(r for r in runs if r)


def _alias_groups(ps: Any) -> List[FrozenSet[str]]:
    return [frozenset(g) for g in ps._BRAND_ALIAS_GROUPS]


def _brand_parts(ps: Any, brand: Any) -> Tuple[Tuple[str, ...], Tuple[str, ...], FrozenSet[str]]:
    """(whole brand run, head run, HOUSE GROUP). The head is the part before the first
    spaced dash only when every token after it is a place word; else the whole brand."""
    text = brand if isinstance(brand, str) else ""
    whole = _tokens(ps, text)
    parts = _SPACED_DASH_RE.split(text, maxsplit=1)
    if len(parts) == 2:
        head = _tokens(ps, parts[0])
        tail = _tokens(ps, parts[1])
        if head and tail and all(t in SV0_PLACE_WORDS for t in tail):
            return whole, head, frozenset(head)
    return whole, whole, frozenset(whole)


def _own(run: Sequence[str], row: Dict[str, Any], groups: Sequence[FrozenSet[str]],
         known: Sequence[Tuple[str, ...]]) -> bool:
    """A known run is OWN to a row: it occurs in the row's brand, or both lie inside one
    alias group, or the brand occurs in it, this last only when the brand is not itself
    a known phrase AND the row's title holds the whole run (a shorter-named house never
    carries a named house's price)."""
    run, brand_whole = tuple(run), tuple(row["whole"])
    if not run or not brand_whole:
        return False
    if _occurs(run, brand_whole):
        return True
    rs, bs = set(run), set(brand_whole)
    if any(rs <= g and bs <= g for g in groups):
        return True
    return (_occurs(brand_whole, run) and brand_whole not in set(known)
            and _occurs(run, row.get("name_run") or ()))


def _brand_is_row(ps: Any, brand: str, row: Dict[str, Any], groups: Sequence[FrozenSet[str]]) -> bool:
    """Rule (f), the house: the parsed brand's tokens equal the row's head group or its
    whole brand tokens, or the two lie inside one alias group."""
    bt = set(_tokens(ps, brand))
    if not bt:
        return False
    whole = set(row["whole"])
    if bt == set(row["group"]) or bt == whole:
        return True
    return bool(whole) and any(bt <= g and whole <= g for g in groups)


def _shop_label(dh: Any, host: Any) -> str:
    """The registrable label of the shop host (the app's helper), hyphens dropped; ''
    for an internationalised label."""
    h = dh.normalize_host(host)
    if not h:
        return ""
    label = dh._registrable_label(h)
    if not label or label.startswith("xn--"):
        return ""
    return label.replace("-", "")


def _own_shop(dh: Any, host: Any, head: Sequence[str], whole: Sequence[str]) -> bool:
    """C3: the offer is on the house's own shop iff the label EQUALS the head's or the
    whole brand's tokens joined (equality, never 'contains')."""
    label = _shop_label(dh, host)
    if not label:
        return False
    names = {"".join(head), "".join(whole)} - {""}
    return label in names


def _url_host(dh: Any, url: Any) -> str:
    if not isinstance(url, str) or not url.strip():
        return ""
    try:
        return dh.normalize_host(urlsplit(url.strip()).hostname or "")
    except ValueError:
        return ""


def _same_shop(dh: Any, live_host: str, shop_host: str) -> bool:
    a, b = dh.normalize_host(live_host), dh.normalize_host(shop_host)
    if not a or not b:
        return False
    if a == b or a.endswith("." + b) or b.endswith("." + a):
        return True
    la, lb = _shop_label(dh, a), _shop_label(dh, b)
    return bool(la) and la == lb


def _ts(value: Any) -> Optional[datetime]:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        out = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return out if out.tzinfo is not None else out.replace(tzinfo=timezone.utc)


def _iso_z(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _amount(value: Any) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    out = float(value)
    if not math.isfinite(out) or out <= 0 or out > SV0_MAX_BHD:
        return None
    return out


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""


# --------------------------------------------------------------------------- 3a eligibility
def _eligibility(ps: Any, dh: Any, region: Any, category: Any, product: Any,
                 pd: Any) -> Tuple[bool, Optional[str], str]:
    """(eligible, the reason when not, the hidden live price's host)."""
    if not isinstance(product, dict) or not isinstance(pd, dict):
        return False, "scope", ""
    if "_vision" in product:
        return False, "vision", ""
    if region != SV0_REGION or category != SV0_CATEGORY or pd.get("category") != SV0_CATEGORY:
        return False, "scope", ""
    if isinstance(pd.get(getattr(ps, "P2_SHOWN_KEY", "_p2_shown_price")), dict):
        return False, "guard_pended", ""  # the fairness step holds a live price aside
    price = pd.get("price")
    if not isinstance(price, dict):
        return True, None, ""
    if price.get("_cache_source") == SV0_CACHE_SOURCE:
        return False, "kb_price", ""  # a price already served from the store is never touched
    if price.get("source_method") == "validation_rejected":
        return False, "validation_rejected", ""
    if price.get("unavailable") is True:
        pre = pd.get(SV0_PRESCORING_STASH)
        if pre == "out_of_stock":
            return False, "live_out_of_stock", ""
        if pre:
            return True, None, ""
        if pd.get(SV0_REGION_STASH) == "region_currency_mismatch":
            return True, None, ""
        if price.get("reason") == "size_mismatch" and _size_pend_on():
            # SV0b: the reconcile's size pend; the slot's typed size and the stored size decide below
            return True, None, ""
        return False, "guard_pended", ""
    try:
        cp = copy.deepcopy(price)
        name = pd.get("full_name") or pd.get("name") or ""
        cat = pd.get("category") or ps._infer_category_from_query(name)
        hidden = False
        if ps.region_currency_guard_enabled():
            from app.services.exchange_rate_service import get_region_currency

            pcur = str(cp.get("currency") or "").upper()
            if pcur and pcur != get_region_currency(region).upper():
                hidden = True
        if not hidden:
            hidden = not ps.is_price_showable(name, cp, cat, enforce_correctness=True)
        live_host = _url_host(dh, cp.get("url")) if hidden else ""
    except Exception:  # noqa: BLE001 - a fault in the check leaves the slot alone
        return False, "check_failed", ""
    if not hidden:
        return False, R_SHOWN, ""
    return True, None, live_host


def _stock_evidence(dh: Any, pd: Any, ask: Dict[str, Any]) -> Tuple[str, Optional[str]]:
    """SV0c: the size pend's stash as evidence for this slot: (the exact host of a hidden listing
    that was out of stock at the typed size, the refusal when its shop is unknown). Only in SV0b's
    case (a size pend, the size switch on); otherwise, with no stash, a stock state other than
    false, or a listing size other than the typed size: no evidence."""
    price = pd.get("price") if isinstance(pd, dict) else None
    if not (isinstance(price, dict) and price.get("unavailable") is True
            and price.get("reason") == "size_mismatch" and _size_pend_on()):
        return "", None
    stash = pd.get(SV0_SIZE_PEND_STASH)
    if not isinstance(stash, dict) or stash.get("in_stock") is not False:
        return "", None
    size = stash.get("size_ml")
    if isinstance(size, bool) or not isinstance(size, int) or size != ask.get("size"):
        return "", None
    host = dh.normalize_host(stash.get("host"))
    return (host, None) if host else ("", "live_out_of_stock")


# --------------------------------------------------------------------------- 3c the user's text
def _raw_text(i: int, product: Dict[str, Any], query: Any,
              explicit_pair: Any) -> Tuple[Optional[str], bool, Optional[str]]:
    """(RAW_i, whether RAW_i is the slot's own text, the refusal reason when None)."""
    if explicit_pair:
        try:
            value = explicit_pair[i]
        except (IndexError, KeyError, TypeError):
            return None, False, "no_text"
        return (value, True, None) if isinstance(value, str) and value.strip() else (None, False, "no_text")
    if product.get("_explicit") is True:
        name = product.get("name")
        return (name, True, None) if isinstance(name, str) and name.strip() else (None, False, "no_text")
    q = query if isinstance(query, str) else ""
    if len(_VS_RE.findall(q)) > 1:
        return None, False, "query_ambiguous"  # a second " vs ": the slots have no sure text
    parts = _VS_RE.split(q, maxsplit=1)
    if len(parts) == 2 and parts[0].strip() and parts[1].strip():
        return parts[i].strip(), True, None
    return (q, False, None) if q.strip() else (None, False, "no_text")


def _ask(ps: Any, product: Dict[str, Any], raw: str, own_text: bool, query: Any) -> Dict[str, Any]:
    """The asked product from the user's own text; raises _Refused."""
    name, variant = _text(product.get("name")), _text(product.get("variant"))
    search_query = _text(product.get("search_query"))
    parsed = (name, variant, search_query)
    sizes = _sizes(ps, raw)
    if not sizes:
        raise _Refused("asked_no_size")
    if len(sizes) > 1:
        raise _Refused("asked_size_ambiguous")
    size = next(iter(sizes))
    if any(_sizes(ps, f) - {size} for f in parsed):
        raise _Refused("asked_size_ambiguous")
    labels = _conc_labels(ps, raw)
    if not labels:
        raise _Refused("asked_no_concentration")
    if len(labels) > 1:
        raise _Refused("asked_conc_ambiguous")
    conc = next(iter(labels))
    if any(_conc_labels(ps, f) - {conc} for f in parsed):
        raise _Refused("asked_conc_ambiguous")
    aud = _aud(ps, raw)
    if aud == "both":
        raise _Refused("audience_doubt")
    known = _known_runs(ps)
    raw_run = _tokens(ps, raw)
    named = [k for k in known if _occurs(k, raw_run)]
    brand = _text(product.get("brand")).strip()
    guess: Optional[Tuple[str, ...]] = None
    if brand:
        brand_run = _tokens(ps, brand)
        if brand_run and _occurs(brand_run, raw_run):
            if brand_run not in named:
                named.append(brand_run)
        else:
            guess = brand_run
    core_src = raw if own_text else (name + " " + variant)
    core0 = _core(ps, core_src, named)
    alias = set().union(*_alias_groups(ps)) if _alias_groups(ps) else set()
    flt = sorted(t for t in core0 if len(t) >= SV0_MIN_FILTER_CHARS
                 and t not in SV0_PADDING_WORDS and t not in alias)
    if not flt:
        raise _Refused("asked_core_short")
    return {
        "raw": raw, "own_text": own_text, "size": size, "conc": conc, "aud": aud,
        "named": named, "known": known, "guess": guess, "brand": brand,
        "name": name, "variant": variant, "search_query": search_query,
        "core_src": core_src, "filter": flt, "raw_run": raw_run, "name_words": _name_words(ps, raw),
        "qtok": set(_tokens(ps, query)),
    }


def _alike(text: Any) -> Any:
    """SV0-APOSTROPHE: the text with every apostrophe as the straight one; anything else as it is."""
    if not isinstance(text, str):
        return text
    return _L_STRENGTH_RE.sub("", _APOSTROPHE_RE.sub("'", text))


def _wide(ps: Any, ask: Dict[str, Any]) -> List[str]:
    """SV0-APOSTROPHE: the part of each search word that every spelling of it holds: the longest one between its
    signs, without a leading l, d or j before a vowel or an h, and without a last s."""
    typed = {"".join(_tokens(ps, word)): [part for side in word.split("'") for part in _tokens(ps, side)]
             for word in _SIGNED_RE.findall(ask["core_src"])}
    return [max((_PARTED_RE.sub("", part) for part in typed.get(word) or [word]), key=len) for word in ask["filter"]]


def _ask_or_why(*question: Any) -> Any:
    """What _ask returns, or the word of its refusal."""
    try:
        return _ask(*question)
    except _Refused as refusal:
        return refusal.reason


def _asked_alike(ps: Any, product: Dict[str, Any], raw: str, own_text: bool, query: Any) -> Dict[str, Any]:
    """SV0-APOSTROPHE: the question with one sign for all of them, and ``wide``, its wider search words. Where
    its text then reads otherwise, ``typed`` is the one without this switch, or the word that refuses it, and
    ``joined`` the words that it has only with one sign. With a part of fewer than three letters or digits among
    the wider words: the question without this switch alone."""
    typed = ask = _ask_or_why(ps, product, raw, own_text, query)
    alike = {key: _alike(value) for key, value in product.items()}, _alike(raw), own_text, _alike(query)
    if alike != (product, raw, own_text, query):
        ask = _ask_or_why(ps, *alike)
    wide = [] if isinstance(ask, str) else _wide(ps, ask)
    if isinstance(ask, str) or any(len(part) < SV0_MIN_PART_CHARS for part in wide):
        if isinstance(typed, str):
            raise _Refused(typed)
        return {"ask": typed}
    slot = {"ask": dict(ask, wide=wide)}
    if ask == typed:
        return slot
    joined: FrozenSet[str] = frozenset()
    if not isinstance(typed, str):
        joined = frozenset(_tokens(ps, ask["core_src"])).difference(_tokens(ps, typed["core_src"]))
    return dict(slot, typed=typed, joined=joined)


def _question(ps: Any, product: Dict[str, Any], raw: str, own_text: bool, query: Any, by_key: str) -> Dict[str, Any]:
    """What a slot asks: its ``ask``, and what _asked_alike adds to it; raises _Refused."""
    if by_key and _apostrophe_on():
        try:
            with _key_faults():
                return _asked_alike(ps, product, raw, own_text, query)
        except _KeyFault as fault:
            logger.warning("[SV0K] reading failed: %s", fault)
    return {"ask": _ask(ps, product, raw, own_text, query)}


# --------------------------------------------------------------------------- 3c the match
def _extra_reason(ps: Any, run: Sequence[str], text: str, ask: Dict[str, Any], row: Dict[str, Any],
                  groups: Sequence[FrozenSet[str]]) -> Optional[str]:
    """The reason a text that holds the asked core plus more words is refused: an
    untyped pack word, a counterfeit word or another known house; else None."""
    if (set(run) & SV0_PACK_WORDS) - set(ask["raw_run"]):
        return "pack_word"
    if ps.is_counterfeit_listing(text):
        return "counterfeit"
    for k in ask["known"]:
        if _occurs(k, run) and not _own(k, row, groups, ask["known"]):
            return "title_names_other_house"
    return None


def _row_fit(ps: Any, row: Dict[str, Any], ask: Dict[str, Any], groups: Sequence[FrozenSet[str]],
             use_named: bool = True) -> Optional[str]:
    """None when the stored row fits the asked product; else the reason ('' when the
    row is another product: its core differs and holds no refusing extra word).
    ``use_named`` False is the reading under the row's own brand alone (the named runs
    of the user's text are not removed); it never stores the asked core."""
    runs = (list(ask["named"]) if use_named else []) + [row["whole"], row["head"]]
    asked_core = _core(ps, ask["core_src"], runs)
    if use_named:
        row["asked_core"] = asked_core
    reading = ask.get("reading")  # CK2b-P2-6: None: by the word lists
    if reading is not None:
        why = reading.product(row["id"])
        if why is not None:
            return why
    else:
        row_core = _core(ps, row["name"], [row["whole"], row["head"]])
        if row_core != asked_core:
            if asked_core and asked_core < row_core:
                return _extra_reason(ps, _tokens(ps, row["name"]), row["name"], ask, row, groups) or ""
            return ""
    if not any(len(t) >= SV0_MIN_CORE_CHARS for t in asked_core):
        return "asked_core_short"
    if not ask["own_text"] and not asked_core <= ask["qtok"]:
        return "asked_core_not_typed"
    if reading is None:
        if row["concentration"] != ask["conc"] or (_conc_labels(ps, row["name"]) - {ask["conc"]}):
            return "conc_mismatch"
        col = row["audience"]
        col_aud = "none" if col is None else (col if col in ("men", "women", "unisex") else "both")
        sides = {ask["aud"], col_aud, _aud(ps, row["name"])}
        if len(sides) != 1 or "both" in sides:
            return "audience_doubt"
    raw_tokens = set(ask["raw_run"])
    if (set(_tokens(ps, row["name"])) & SV0_PACK_WORDS) - raw_tokens:
        return "pack_word"
    if ps.is_counterfeit_listing(row["name"]):
        return "counterfeit"
    name_run = _tokens(ps, row["name"])
    for k in ask["known"]:
        if _occurs(k, name_run) and not _own(k, row, groups, ask["known"]):
            return "title_names_other_house"
    return None


def _parse_rows(data: List[Any]) -> Tuple[List[Dict[str, Any]], bool]:
    """(the readable product rows by id, whether any row was malformed)."""
    rows = {}
    bad = False
    for raw in data:
        if not isinstance(raw, dict):
            bad = True
            continue
        rid, brand, name = raw.get("id"), raw.get("brand"), raw.get("name")
        if not (isinstance(rid, str) and rid and isinstance(brand, str) and brand.strip()
                and isinstance(name, str) and name.strip()):
            bad = True
            continue
        conc = raw.get("concentration")
        aud = raw.get("audience")
        rows[rid] = {"id": rid, "brand": brand, "name": name,
                     "concentration": conc if isinstance(conc, str) else None,
                     "audience": aud if (aud is None or isinstance(aud, str)) else "?"}
    return [rows[k] for k in sorted(rows)], bad


def _choose(ps: Any, rows: List[Dict[str, Any]], ask: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], bool, bool]:
    """(the fitting rows of the chosen house group, whether it is the no-house case,
    whether the two-word rule applies); raises _Refused."""
    groups = _alias_groups(ps)
    fits: List[Dict[str, Any]] = []
    first_reason: Optional[str] = None
    for row in rows:
        reason = _row_fit(ps, row, ask, groups)
        if reason is None:
            fits.append(row)
        elif reason and first_reason is None:
            first_reason = reason
    if not fits:
        raise _Refused(first_reason or "no_candidate")
    name_words = ask["name_words"]
    known_set = set(ask["known"])
    for k in ask["named"]:
        if k in known_set and not any(_own(k, r, groups, ask["known"]) for r in fits):
            raise _Refused("named_house_not_stored")

    def _user_named(r: Dict[str, Any]) -> bool:
        return any(_own(n, r, groups, ask["known"]) for n in ask["named"])

    def _named(r: Dict[str, Any]) -> bool:
        return _user_named(r) or _occurs(r["head"], name_words) or _occurs(r["whole"], name_words)

    named_rows = [r for r in fits if _named(r)]
    if named_rows:
        if len({r["group"] for r in named_rows}) != 1:
            raise _Refused("house_ambiguous")
        group = named_rows[0]["group"]
        # Two readings of the user's text fitting two house groups refuse: a row of
        # another group that fits the text under its own brand alone.
        for r in rows:
            if r["group"] != group and _row_fit(ps, r, ask, groups, use_named=False) is None:
                raise _Refused("house_ambiguous")
        user_named = any(_user_named(r) for r in named_rows)
        # Named only by a stored brand (the shop's vendor text, not the user's naming):
        # no fitting row of another group may exist, and the two-word rule holds.
        if not user_named and any(r["group"] != group for r in fits):
            raise _Refused("house_ambiguous")
        return named_rows, False, not user_named
    if ask["named"]:
        raise _Refused("named_house_not_stored")
    house = {r["group"] for r in fits}
    if len(house) != 1:
        raise _Refused("house_ambiguous")
    group = next(iter(house))
    guess = ask["guess"]
    if guess is not None:
        gt = set(guess)
        if not gt or not (gt == set(group) or any(gt == set(r["whole"]) for r in fits)):
            raise _Refused("house_disagrees")
    if group not in {frozenset(k) for k in ask["known"]}:
        raise _Refused("house_not_known")
    return fits, True, True


def _rule_f(ps: Any, chosen: List[Dict[str, Any]], ask: Dict[str, Any], no_house: bool) -> None:
    """Rule (f): the slot's own parsed fields must be the product of its text. The house
    test runs in EVERY branch (named or not); ``no_house`` is never consulted for it."""
    groups = _alias_groups(ps)
    parsed_name = ask["name"] + " " + ask["variant"]
    for row in chosen:
        runs = list(ask["named"]) + [row["whole"], row["head"]]
        if _core(ps, parsed_name, runs) != row["asked_core"]:
            raise _Refused("raw_slot_mismatch")
    parsed_aud = _aud(ps, parsed_name + " " + ask["search_query"])
    if parsed_aud == "both" or parsed_aud != ask["aud"]:
        raise _Refused("raw_slot_mismatch")
    if ask["brand"]:
        for row in chosen:
            if not _brand_is_row(ps, ask["brand"], row, groups):
                raise _Refused("raw_slot_mismatch")


# --------------------------------------------------------------------------- 3c the address
def _slug(url: str) -> Optional[str]:
    try:
        path = urlsplit(url).path or ""
    except ValueError:
        return None
    segments = [s for s in path.split("/") if s]
    return segments[-1] if segments else None


def _address_reason(ps: Any, offer: Dict[str, Any], row: Dict[str, Any], ask: Dict[str, Any],
                    groups: Sequence[FrozenSet[str]]) -> Tuple[Optional[str], Tuple[str, ...]]:
    """(the address rule's reason or None, the slug's tokens)."""
    seg = _slug(offer["url"])
    if not seg or "%" in seg:
        return "slug_unverified", ()
    by_key = ask.get("reading") is not None  # CK2b-P2-6: _said has noted the store key's word
    asked_core = row["asked_core"]
    if not any(ch.isdigit() for t in asked_core for ch in t):
        seg = _DIGITS_TAIL_RE.sub("", seg)
    slug = seg.replace("-", " ").replace("_", " ")
    slug_run = _tokens(ps, slug)
    if by_key:
        if offer["page"]:
            return offer["page"], slug_run
    else:
        slug_core = _core(ps, slug, [row["whole"], row["head"]])
        if slug_core != asked_core:
            extra = None
            if asked_core and asked_core < slug_core:
                extra = _extra_reason(ps, slug_run, slug, ask, row, groups)
            return extra or "slug_unverified", slug_run
    if (set(slug_run) & SV0_PACK_WORDS) - set(ask["raw_run"]):
        return "pack_word", slug_run
    if not by_key:
        stated = {a for a in (ask["aud"], row["col_aud"], _aud(ps, row["name"])) if a != "none"}
        slug_aud = _aud(ps, slug)
        if stated:
            if len(stated) != 1 or slug_aud != next(iter(stated)):
                return "slug_unverified", slug_run
        elif slug_aud != "none":
            return "slug_unverified", slug_run
        if _conc_labels(ps, slug) - {ask["conc"]}:
            return "slug_unverified", slug_run
    slug_sizes = _sizes(ps, slug)
    if slug_sizes and slug_sizes != {ask["size"]}:
        return "slug_unverified", slug_run
    if ps.is_counterfeit_listing(slug):
        return "counterfeit", slug_run
    for k in ask["known"]:
        if _occurs(k, slug_run) and not _own(k, row, groups, ask["known"]):
            return "title_names_other_house", slug_run
    return None, slug_run


# --------------------------------------------------------------------------- 3d the offer
def _offer_reason(ps: Any, dh: Any, offer: Dict[str, Any], shop: Optional[Dict[str, Any]],
                  ctx: Dict[str, Any], serve: bool) -> Optional[str]:
    """Steps 1 to 7 for one offer row. ``serve`` False is the pool's looser check
    (no rung, no stock, no terms)."""
    now = ctx["now"]
    if shop is None:
        return "shop_status"
    if (offer["market"] != SV0_MARKET or offer["currency"] != SV0_CURRENCY
            or shop.get("country") != SV0_MARKET):
        return "market"
    if serve:
        rung = offer["rung"]
        if rung not in SV0_RUNGS:
            return "rung"
        if rung == SV0_HINTED_RUNG and shop.get("currency_hint") != SV0_CURRENCY:
            return "rung"
        if offer["in_stock"] is not True:
            return "stock"
    seen = offer["seen"]
    if seen is None:
        return "age"
    if seen > now + timedelta(seconds=SV0_FUTURE_SKEW_SECONDS):
        return "future"
    if (now - seen).total_seconds() > ctx.get("max_age", SV0_MAX_AGE_SECONDS):
        return "age"
    if seen < SV0_NOT_BEFORE:
        return "before_strict"
    if shop.get("status") != "live" or shop.get("deny") is not False:
        return "shop_status"
    if serve:
        tos = shop.get("tos")
        if not isinstance(tos, dict) or tos.get("verdict") != "allowed":
            return "shop_terms"
    host = offer["host"]
    if dh.is_denied_host(host) or not dh.kb_source_allowed(offer["url"]):
        return "shop_denied"
    if offer["amount"] is None:
        return "absurd"
    url_host, shop_host = _url_host(dh, offer["url"]), dh.normalize_host(host)
    if not url_host or not shop_host or not (url_host == shop_host or url_host.endswith("." + shop_host)):
        return "slug_unverified"
    row = ctx["rows_by_variant"].get(offer["variant_id"])
    if row is None:
        return "no_candidate"
    reason, slug_run = _address_reason(ps, offer, row, ctx["ask"], ctx["groups"])
    if reason:
        return reason
    own = _own_shop(dh, host, row["head"], row["whole"])
    if ctx["no_house"]:
        if not (own or _occurs(row["head"], row["name_run"]) or _occurs(row["head"], slug_run)):
            return "brand_not_in_title"
    if ctx["word_rule"] and len(row["asked_core"]) < 2:
        if not (own and ctx["word_unique"].get(row["id"]) is True):
            return "asked_core_short"
    return None


def _collision(rows: List[Dict[str, Any]]) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Step 8 over one shop's passing candidates: the kept row or 'collision'."""
    by_variant: Dict[str, List[Dict[str, Any]]] = {}
    for o in rows:
        by_variant.setdefault(o["variant_id"], []).append(o)
    kept = []
    for vid in sorted(by_variant):
        group = by_variant[vid]
        amounts = {o["amount"] for o in group}
        if len(amounts) == 1:
            servable = [o for o in group if o["lvs"] != "list"]
            if not servable:
                return None, "collision"
            kept.append(sorted(servable, key=lambda o: (-o["seen"].timestamp(), o["id"]))[0])
            continue
        kinds = sorted(o["lvs"] for o in group)
        if len(group) == 2 and kinds == ["list", "sale"]:
            sale = [o for o in group if o["lvs"] == "sale"][0]
            lst = [o for o in group if o["lvs"] == "list"][0]
            if lst["amount"] > sale["amount"]:
                kept.append(sale)
                continue
        return None, "collision"
    if not kept or len({o["amount"] for o in kept}) != 1:
        return None, "collision"
    return sorted(kept, key=lambda o: (-o["seen"].timestamp(), o["id"]))[0], None


def _median(values: List[float]) -> float:
    vals = sorted(values)
    n = len(vals)
    mid = n // 2
    return vals[mid] if n % 2 else (vals[mid - 1] + vals[mid]) / 2.0


def _warns(ps: Any, dh: Any, offer: Dict[str, Any], shop: Optional[Dict[str, Any]], ctx: Dict[str, Any]) -> bool:
    """CK2b-P2-6: whether a price that the store key does not take still speaks of the asked bottle:
    its address leaves the gender out, or the word lists take it."""
    return any(_offer_reason(ps, dh, offer, shop, dict(ctx, ask=ask), False) in (None, "address_silent")
               for ask in (ctx["ask"], ctx["plain"]))


def _without(voices: Voices, hosts: Collection[str]) -> Voices:
    """What the shops say but for these. The young prices of PRICE-LIFE stay: each price that came
    through the rules has been held against every one of them. So do the older ones of OLD-WITNESS and
    those that only warn: they are no prices that came through."""
    pool, *others = voices
    return ({host: a for host, a in pool.items() if host not in hosts}, *others)


def _far(amount: float, voices: Voices) -> bool:
    """Step 8: True where this price is too far from what the other shops say: from the one other price,
    or from the middle price of three or more. In a longer look (PRICE-LIFE) also where it is too far from
    any shop's price of at most seven days, or where two of those are too far from each other. OLD-WITNESS:
    also where it is too far once the older prices speak beside the others. They are asked on top and not
    instead: a middle price among them settles no doubt between two younger ones. CK2b-P2-6: the same for
    the prices that only warn, the younger and the older ones each for themselves."""
    pool, young, *groups = (list(part.values()) for part in voices)
    if young and max(amount, *young) > SV0_FAR_RATIO * min(amount, *young):
        return True
    on_top: List[List[float]] = [[]]
    for group in groups:  # each of them alone, and with every other one
        on_top += [more + group for more in on_top]
    return any(_apart(amount, pool + more) for more in on_top)


def _apart(amount: float, pool: List[float]) -> bool:
    """Whether this one of the prices is too far from the other one, or from the middle one of three
    or more."""
    if len(pool) == 2:
        a, b = sorted(pool)
        return b > SV0_FAR_RATIO * a
    if len(pool) >= 3:
        m = _median(pool)
        ratio = amount / m if m > 0 else float("inf")
        return ratio > SV0_FAR_RATIO or ratio < 1.0 / SV0_FAR_RATIO
    return False


def _that_speak(ps: Any, dh: Any, cands: List[Dict[str, Any]], shop: Any, ctx: Dict[str, Any]
                ) -> Tuple[List[Dict[str, Any]], bool]:
    """(The offers of one walk that have a say in the rule against far prices; whether they only warn.)
    CK2b-P2-6: where the store key takes none of them, those that still speak of the bottle. They only
    warn, unless the word lists take one: that one has the say that it has without the key."""
    said = [o for o in cands if _offer_reason(ps, dh, o, shop, ctx, False) is None]
    if said or ctx.get("plain") is None:
        return said, False
    by_words = {**ctx, "ask": ctx["plain"]}
    only_warn = not any(_offer_reason(ps, dh, o, shop, by_words, False) is None for o in cands)
    if only_warn and "alone" in ctx:  # PRICE-LOWEST asks which price comes first without them
        return [], False
    return [o for o in cands if _warns(ps, dh, o, shop, ctx)], only_warn


def _one_look(ps: Any, dh: Any, offers: List[Dict[str, Any]], shops: Dict[str, Dict[str, Any]],
              shop_newest: Dict[str, Optional[datetime]], ctx: Dict[str, Any]
              ) -> Tuple[List[Dict[str, Any]], str, List[Dict[str, Any]], bool, Voices, bool]:
    """Steps 0 to 8 at one age limit: (the offers that came through, one per shop; the reason; the
    prices that speak of the bottle: one of each shop, or all of a shop whose own prices contradict
    each other; whether a price was refused because another one contradicts it; what _far asks;
    OLD-WITNESS: whether only the older prices hold one back)."""
    window = timedelta(seconds=SV0_WALK_WINDOW_SECONDS)
    by_host: Dict[str, List[Dict[str, Any]]] = {}
    for o in offers:
        by_host.setdefault(o["host"], []).append(o)
    serve_kept: Dict[str, Dict[str, Any]] = {}
    pool_kept: Dict[str, Dict[str, Any]] = {}
    speaking: List[Dict[str, Any]] = []
    shop_reason: Dict[str, str] = {}
    longer = ctx.get("max_age", 0) > SV0_MAX_AGE_SECONDS  # PRICE-LIFE
    young: Dict[str, float] = {}
    old: Dict[str, float] = {}
    aside: Dict[str, float] = {}  # CK2b-P2-6
    old_aside: Dict[str, float] = {}  # the same, by OLD-WITNESS
    for host in sorted(by_host):
        rows = by_host[host]
        shop = shops.get(host)
        readable = [o for o in rows if o["seen"] is not None]
        if not readable:
            shop_reason[host] = "age"
            continue
        newest = max(o["seen"] for o in readable)
        cands = [o for o in readable if o["seen"] >= newest - window]
        older = [o for o in rows if o not in cands]
        # pool (no rung, no stock, no terms): the newest walk only
        pool_pass, only_warn = _that_speak(ps, dh, cands, shop, ctx)
        if pool_pass:
            pk, _pr = _collision(pool_pass)
            if pk is not None and only_warn:
                aside[host] = pk["amount"]
            elif pk is not None:
                pool_kept[host] = pk
            speaking += [pk] if pk is not None else pool_pass
        elif ctx.get("plain") is not None and "alone" not in ctx:
            # CK2b-P2-6: over the age limit it still speaks, not here
            late = [o for o in cands if _warns(ps, dh, o, shop, {**ctx, "now": o["seen"]})]
            lk, _lr = _collision(late)  # its price, not the one that is crossed out beside it
            speaking += [lk] if lk is not None else late
        if longer:  # PRICE-LIFE: the shop's price in the pool of the seven days
            yk, _yr = _collision([o for o in pool_pass if (ctx["now"] - o["seen"]).total_seconds() <= SV0_MAX_AGE_SECONDS])
            if yk is not None:
                young[host] = yk["amount"]
        sn = shop_newest.get(host)
        if sn is None or (sn - newest) > window:
            shop_reason[host] = "left_feed"
            continue
        if (not longer and "alone" not in ctx and (ctx["now"] - newest).total_seconds() > SV0_MAX_AGE_SECONDS
                and _old_witness_on()):
            aged = {**ctx, "max_age": SV0_LONG_AGE_SECONDS}  # OLD-WITNESS: the pool's checks, but for the age
            spoke, warns = _that_speak(ps, dh, cands, shop, aged)
            wk, _wr = _collision(spoke)
            if wk is not None:
                (old_aside if warns else old)[host] = wk["amount"]
        reasons = {o["id"]: _offer_reason(ps, dh, o, shop, ctx, True) for o in cands}
        passing = [o for o in cands if reasons[o["id"]] is None]
        if not passing:
            if any(_offer_reason(ps, dh, o, shop, ctx, True) is None for o in older):
                shop_reason[host] = "superseded"
            else:
                first = sorted(cands, key=lambda o: (-o["seen"].timestamp(), o["id"]))[0]
                shop_reason[host] = reasons[first["id"]] or "no_offer"
            continue
        kept, why = _collision(passing)
        if kept is None:
            shop_reason[host] = why or "collision"
            continue
        pk = pool_kept.get(host)
        if pk is None or pk["amount"] != kept["amount"]:
            shop_reason[host] = "collision"
            continue
        serve_kept[host] = kept
    voices = {h: o["amount"] for h, o in pool_kept.items()}, young, old, aside, old_aside
    passing_hosts, by_old = [], False
    for host in sorted(serve_kept):
        if _far(serve_kept[host]["amount"], voices):
            shop_reason[host] = "far_price"
            by_old = by_old or not _far(serve_kept[host]["amount"], (voices[0], young, {}, aside, {}))  # OLD-WITNESS
            continue
        passing_hosts.append(host)
    contradicted = not {"far_price", "collision"}.isdisjoint(shop_reason.values())
    if not passing_hosts:
        if by_old:
            return [], "far_price", speaking, contradicted, voices, by_old
        for host in sorted(shop_reason):
            return [], shop_reason[host], speaking, contradicted, voices, by_old
        return [], "no_offer", speaking, contradicted, voices, by_old
    return [serve_kept[h] for h in passing_hosts], R_SERVED, speaking, contradicted, voices, by_old


def _both_ages(ps: Any, dh: Any, offers: List[Dict[str, Any]], shops: Dict[str, Dict[str, Any]],
               shop_newest: Dict[str, Optional[datetime]], ctx: Dict[str, Any]
               ) -> Tuple[List[Dict[str, Any]], str, List[Dict[str, Any]], bool, Voices]:
    """_one_look; without an age limit in ctx: with seven days and, where no price came through and
    PRICE-LIFE is on, once more with fourteen (OLD-WITNESS: not where only the older prices hold one
    back, one of them could be shown there)."""
    *look, by_old = _one_look(ps, dh, offers, shops, shop_newest, ctx)
    if not look[0] and "max_age" not in ctx and not by_old and _price_life_on():  # PRICE-LIFE
        *look, _by_old = _one_look(ps, dh, offers, shops, shop_newest, {**ctx, "max_age": SV0_LONG_AGE_SECONDS})
    return tuple(look)


def _verdicts(ps: Any, dh: Any, offers: List[Dict[str, Any]], shops: Dict[str, Dict[str, Any]],
              shop_newest: Dict[str, Optional[datetime]], ctx: Dict[str, Any]
              ) -> Tuple[List[Dict[str, Any]], str, Voices]:
    """Steps 0 to 8: (the offers that came through, one per shop; the reason; what _far asks)."""
    if "packs" in ctx:  # CK2b-P2-6
        with _key_faults():
            return _by_steps(ps, dh, offers, shops, shop_newest, ctx)
    passing, reason, _speaking, _contradicted, voices = _both_ages(ps, dh, offers, shops, shop_newest, ctx)
    return passing, reason, voices


def _read_last(offer: Dict[str, Any]) -> Tuple[float, float, str]:
    """The order of today: the price read last; of two, the lower one."""
    return -offer["seen"].timestamp(), offer["amount"], offer["host"]


def _offer_verdict(ps: Any, dh: Any, offers: List[Dict[str, Any]], shops: Dict[str, Dict[str, Any]],
                   shop_newest: Dict[str, Optional[datetime]], ctx: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], str]:
    """Steps 0 to 9: (the winning offer or None, the reason). The price read last wins. ctx keeps what
    came through, the winner first: PRICE-LOWEST orders the same prices, without a second run of the rules."""
    passing, reason, voices = _verdicts(ps, dh, offers, shops, shop_newest, ctx)
    ctx["through"] = sorted(passing, key=_read_last), voices
    return (ctx["through"][0][0] if passing else None), reason


# --------------------------------------------------------------------------- PRICE-LOWEST: the order
def _lowest_first(offers: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The order in which these prices are tried: the ones read at most 60 hours before the newest of
    them, then the others; in each part the lower amount, the later reading, the name of the host.
    The hours count from the newest price and not from now: the order changes when a shop is read or
    a price reaches its age limit, and not otherwise."""
    if not offers:
        return []
    lately = max(o["seen"] for o in offers) - timedelta(seconds=SV0_LATELY_SECONDS)
    return sorted(offers, key=lambda o: (o["seen"] < lately, o["amount"], -o["seen"].timestamp(), o["host"]))


def _tried(ps: Any, dh: Any, slot: Dict[str, Any], read: Tuple[Any, Any, Any], ctx: Dict[str, Any]) -> Tried:
    """(Every price that came through the offer rules, in the order in which they are tried: its shop, its
    amount, the price as it is shown or None, the word; the shop whose price was read last; what _far
    asks; that shop again, or "" where its price would not be the one read last if the older prices and
    those that only warn had no say; whether the store key reads.) All of them, so that the order of an
    early read is whole whatever the live result rules out. read: the offers, the shops and when each of
    them was read last."""
    passing, voices = ctx["through"]
    order = [(o["host"], o["amount"], *_last_checks(ps, slot, o, ctx)) for o in _lowest_first(passing)]
    today, by_key = passing[0]["host"], ctx.get("plain") is not None
    if len(passing) == 1 or not (by_key or any(voices[2:])):
        return order, today, voices, today, by_key
    alone, _reason, _voices = _verdicts(ps, dh, *read, {**ctx, "alone": True})
    first = min(alone, key=_read_last)["host"] if alone else ""
    return order, today, voices, today if first == today else "", by_key


def _left(dh: Any, slot: Dict[str, Any], tried: Tried) -> Tuple[Collection[str], Voices]:
    """(The shops that the live result rules out; what the shops say without them and without the prices
    that one of the last checks refuses.)"""
    live = {host for host, *_rest in tried[0] if _live_refused(dh, slot, host)}
    return live, _without(tried[2], live | {host for host, _amount, price, _word in tried[0] if price is None})


def _of_today(dh: Any, slot: Dict[str, Any], tried: Tried) -> Tuple[Optional[Dict[str, Any]], str]:
    """(The price that is shown without the order, or None; its word): the one read last. Where the store
    key reads it is asked twice too, unless it is spared (see _first_shown)."""
    order, today, _voices, spared, by_key = tried
    live, rest = _left(dh, slot, tried)
    if today in live:
        return None, "live_refused_same_shop"
    amount, price, word = next(one for host, *one in order if host == today)
    if price is not None and by_key and today != spared and _far(amount, rest):
        return None, "far_price"
    return price, word


def _first_shown(dh: Any, slot: Dict[str, Any], tried: Tried) -> Tuple[Optional[Dict[str, Any]], str, int]:
    """(the first price of the order that may be shown, its word, how many were passed over before
    it); where none may, the reason of the first one. A price that one of the last checks refuses settles
    no doubt between two others: where there is one, a price stands only if it is not too far from the rest
    without it, or if it is the one of today and no older price or one that only warns has made it that.
    The live result has its say here, so that a price comes out the same from an early read and from a read
    at the step."""
    order, _today, _voices, spared, _by_key = tried
    live, rest = _left(dh, slot, tried)
    words: List[str] = []
    for host, amount, price, word in order:
        if host in live:
            word = "live_refused_same_shop"
        elif price is not None:
            if host == spared or not _far(amount, rest):
                return price, word, len(words)
            word = "far_price"
        words.append(word)
    return None, words[0], len(words)


@contextlib.contextmanager
def _on_its_own(what: str) -> Iterator[None]:
    """A fault in here is one of the count ("not counted"), of the order ("not ordered") or of the second
    question by the store key ("not asked twice"): it is named in one line, and the price of today stands."""
    try:
        yield
    except Exception as exc:  # noqa: BLE001 - whatever it was
        logger.warning("[SV0L] %s: %s", what, exc if isinstance(exc, _KeyFault) else type(exc).__name__)


def _log_lowest(dh: Any, slot: Dict[str, Any], tried: Any) -> None:
    """One line of numbers for a slot where a price came through the offer rules: what the order makes of
    the price of today ("dry": what it would make of it)."""
    if not tried:
        return
    with _on_its_own("not counted"):
        price, _word, late = _first_shown(dh, slot, tried)
        shown, _why = _of_today(dh, slot, tried)
        drop = int(10 * (1 - price["amount"] / shown["amount"]) + 1e-9) * 10 if price and shown else 0
        logger.info("[SV0L] changed=%d drop=%d gained=%d late=%d lost=%d", bool(price and shown and price != shown),
                    drop, bool(price and not shown), late, bool(shown and not price))


# --------------------------------------------------------------------------- CK2b-P2-6: by the store key
def _asked_twice(asked: Tried, why: str) -> str:
    """What the second question by the store key made of the price of today, for a slot that ended with this
    word: "kept" or "hidden"; "-" where the price was not asked it (see _tried: one price alone, or a spared
    one), and where another word refuses the slot. asked: the slot's own mark of that question."""
    _order, today, _voices, spared, _by_key = asked
    if today == spared:
        return R_SHOWN
    if why == "far_price":
        return "hidden"
    return "kept" if why.startswith(R_SERVED) else R_SHOWN


def _in_order(dh: Any, slot: Dict[str, Any], tried: Tried) -> str:
    """The same word where the order of PRICE-LOWEST picks: "hidden" where it has come to the price of today and has
    passed it over as too far, "kept" where that is the price it shows; "-" in every other case, also for a spared
    price and after a fault in here, which changes no answer."""
    order, today, _voices, spared, _by_key = tried
    if today == spared:
        return R_SHOWN
    with _on_its_own("not counted"):
        late = _first_shown(dh, slot, tried)[2]
        at, price = next((n, one[2]) for n, one in enumerate(order) if one[0] == today)
        if at == late:
            return "kept"
        if at < late and price is not None and not _live_refused(dh, slot, today):
            return "hidden"
    return R_SHOWN


def _twice(dh: Any, slot: Dict[str, Any], tried: Any, asked: Any, why: str) -> str:
    """That word by the list that gave the answer: the order's (tried), or else the one of the question itself. An
    answer that did not come has none. Asked only where the store key reads (the last part of the list)."""
    if why in SV0_NO_ANSWER:
        return R_SHOWN
    return _in_order(dh, slot, tried) if tried else _asked_twice(asked, why)


def _say_hidden(dh: Any, slot: Dict[str, Any], tried: Any, asked: Any, why: str) -> None:
    """One line where the slot shows no price and that question has hidden the one of today, also where the slot has the
    word of a refused price in front of it. Called once a slot, where its answer is settled."""
    if not why.startswith(R_SERVED) and _twice(dh, slot, tried, asked, why) == "hidden":
        logger.info("[SV0K] refused: asked_twice")


def _by_steps(ps: Any, dh: Any, offers: List[Dict[str, Any]], shops: Dict[str, Dict[str, Any]],
              shop_newest: Dict[str, Optional[datetime]], ctx: Dict[str, Any]
              ) -> Tuple[List[Dict[str, Any]], str, Voices]:
    """The looks by the store key. First the offers that say what is asked and no more, alone, the older ones
    too. Only where none of them has a price and none contradicts another, those join them that say "unisex"
    besides; then in the same way those that leave out the gender, and those that leave out the strength
    ("apply" has taken these two out). A price of a later step is one of a shop without an offer in the steps
    before it, and near every price that spoke in them, also one over the age limit. What may be the price
    of a pack is held back, and no step follows it; where nothing is left, that is the reason. It settles no
    doubt between two others either."""
    word = "no_offer"
    voices: Voices = ({}, {}, {}, {}, {})
    before: List[float] = []
    for step in sorted({o.get("unsaid", 0) for o in offers}):
        joined = [o for o in offers if o.get("unsaid", 0) <= step]
        earlier = {o.get("shop") for o in joined if o.get("unsaid", 0) < step}
        passing, reason, speaking, contradicted, voices = _both_ages(ps, dh, joined, shops, shop_newest, ctx)
        added = [o for o in passing if o.get("shop") not in earlier]
        near = [o for o in added
                if all(max(o["amount"], b) <= SV0_FAR_RATIO * min(o["amount"], b) for b in before)]
        if near:
            held = {o["host"]: _pack(o, *ctx["packs"][1:]) if "alone" in ctx else _held_back(o, *ctx["packs"])
                    for o in near}
            voices = _without(voices, {host for host, why in held.items() if why is not None})
            single = [o for o in near if held[o["host"]] is None]
            kept = [o for o in single if not _far(o["amount"], voices)]
            return kept, reason if kept else "far_price" if single else held[near[0]["host"]], voices
        if added:
            return [], "far_price", voices
        word = word if passing else reason
        if contradicted:
            break
        before += [o["amount"] for o in speaking]
    return [], word, voices


@contextlib.contextmanager
def _key_faults() -> Iterator[None]:
    """A fault in here is one of the reading, not of the read: the slot goes back to the word lists. A
    refusal is no fault."""
    try:
        yield
    except _Refused:
        raise
    except Exception as exc:  # noqa: BLE001 - whatever it was
        raise _KeyFault(type(exc).__name__) from exc


def _by_key(ask: Dict[str, Any], rows: List[Dict[str, Any]], bad_rows: bool) -> Dict[str, Any]:
    """The question with the store key of each product, with the reading by the key and with what that
    holds back; without the last two where the key has no words for the question. Two spellings of one
    house are then one house group: the known one, or the shorter one."""
    with _key_faults():
        from app.services import stored_price_key

        reading = stored_price_key.KeyReading(ask["core_src"], ask["raw"], ask["conc"],
                                              None if ask["aud"] == "none" else ask["aud"], rows, doubt=bad_rows)
        keys = {row["id"]: reading.key(row["id"]) for row in rows}
        if not reading.applies:
            return dict(ask, keys=keys)
        houses = {row["id"]: reading.house(row["id"]) for row in rows}
        words = [reading.product(row["id"]) for row in rows]  # the reading keeps them for _row_fit
    known = {frozenset(k) for k in ask["known"]}
    group: Dict[str, FrozenSet[str]] = {}
    for row in sorted(rows, key=lambda r: (r["group"] not in known, len(r["group"]), sorted(r["group"]))):
        row["own_group"] = row["group"]
        if houses[row["id"]]:
            row["group"] = group.setdefault(houses[row["id"]], row["group"])
    return dict(ask, keys=keys, reading=reading, held={word: words.count(word) for word in SV0_KEY_HELD})


def _said(dh: Any, reading: Any, offers: List[Dict[str, Any]], product_of: Dict[str, str], asked: set,
          sold: set) -> List[Dict[str, Any]]:
    """The offers of the ``asked`` size rows that may answer by the reading, each with its shop, with how it
    answers (``unsaid``), whether it is silent on the gender or the strength, and what is against its page
    address (None: nothing). The offers of smaller sizes only tell the reading more of their products."""
    from app.services import stored_price_key

    pages, smaller = {}, []
    for n, o in enumerate(offers):
        product_id, segment = product_of[o["variant_id"]], _slug(o["url"])
        if o["variant_id"] in asked:
            pages[n] = (product_id, _shop_label(dh, o["host"]) or o["host"], segment)
        else:
            smaller.append((product_id, segment))
    ranks = reading.rank(pages, sold, smaller)
    return [dict(offers[n], shop=pages[n][1], unsaid=ranks[n], silent=ranks[n] > stored_price_key.UNISEX_TOO,
                 page=reading.address(pages[n][0], pages[n][2])) for n in sorted(ranks)]


# --------------------------------------------------------------------------- 3f the read
def _data(resp: Any) -> List[Any]:
    data = getattr(resp, "data", None)
    if not isinstance(data, list):
        raise ValueError("malformed response")
    return data


def _q_products(client: Any, column: str, tokens: Sequence[str]) -> List[Any]:
    query = client.table(SV0_PRODUCTS_TABLE).select(SV0_PRODUCT_COLUMNS)
    for tok in tokens:
        query = query.ilike(column, "%" + tok + "%")
    return _data(query.limit(SV0_PRODUCT_ROWS_LIMIT).execute())


def _few(client: Any, column: str, words: Sequence[str]) -> Optional[List[Any]]:
    """The products with these search words; None where they match too many to read them all."""
    rows = _q_products(client, column, words)
    return rows if len(rows) < SV0_PRODUCT_ROWS_LIMIT else None


def _found(client: Any, column: str, ask: Dict[str, Any], slot: Optional[Dict[str, Any]]) -> Optional[List[Any]]:
    """The products with the search words of the question, or None. SV0-APOSTROPHE: with its wider ones; where
    these match too many, with the words as they are, and by the id also with the wider ones and the typed house:
    ``narrowed`` in the slot tells it. slot: None without that switch, and in the second look."""
    if slot is None or ask["wide"] == ask["filter"]:
        return _few(client, column, ask["filter"])
    rows = _few(client, column, ask["wide"])
    if rows is None:
        slot["narrowed"] = True
        rows = _few(client, column, ask["filter"])
        house = sorted({word for run in ask["named"] for word in run})
        if rows is not None and house and column == "id":
            rows = rows + (_few(client, column, ask["wide"] + house) or [])
    return rows


def _one_sign(rows: List[Dict[str, Any]], words: Sequence[str]) -> FrozenSet[str]:
    """SV0-APOSTROPHE: the stored texts with one sign, the title also as it is. Returns the refusals that may come
    of a text that reads otherwise so, and of a product that the search does not find with these words."""
    of_it: FrozenSet[str] = frozenset()
    for row in rows:
        alike = {key: _alike(row[key]) for key in ("brand", "name")}
        if any(alike[key] != row[key] for key in alike):
            of_it |= SV0_BY_TEXT
        if not any(all(word in row[key].lower() for word in words) for key in ("id", "name")):
            of_it |= SV0_BY_WORDS
        row.update(alike, title=row["name"])
    return of_it


def _parse_offer(raw: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    host, vid, url = raw.get("merchant_id"), raw.get("variant_id"), raw.get("canonical_url")
    if not (isinstance(host, str) and host and isinstance(vid, str) and vid and isinstance(url, str) and url):
        return None
    lvs = raw.get("list_vs_sale")
    return {
        "id": str(raw.get("id") or ""), "variant_id": vid, "host": host, "url": url,
        "market": raw.get("market"), "currency": raw.get("observed_currency"),
        "rung": raw.get("evidence_rung"), "in_stock": raw.get("in_stock"),
        "lvs": lvs if isinstance(lvs, str) else "unknown",
        "amount": _amount(raw.get("amount")), "seen": _ts(raw.get("last_seen")),
    }


def _served_market(client: Any, offers: List[Dict[str, Any]]
                   ) -> Tuple[List[Dict[str, Any]], List[str], Dict[str, Dict[str, Any]]]:
    """SV0-MKT: (the offers of the served market's shops, their hosts, the shop rows read).

    A shop is of the served market when one of its offers is market BH in BHD and its shop row
    names Bahrain or is missing (a doubt counts against the bound): the fields of the offer
    test's market step. A kept shop keeps ALL its offers, so its newest walk is unchanged."""
    bh = sorted({o["host"] for o in offers
                 if o["market"] == SV0_MARKET and o["currency"] == SV0_CURRENCY})
    if not bh:
        raise _Refused("market")
    q5 = _data(client.table(SV0_MERCHANTS_TABLE).select(SV0_MERCHANT_COLUMNS)
               .in_("host", bh).limit(SV0_MERCHANT_ROWS_LIMIT).execute())
    if len(q5) >= SV0_MERCHANT_ROWS_LIMIT:
        raise _Refused("too_many")
    shops = {s["host"]: s for s in q5 if isinstance(s, dict) and isinstance(s.get("host"), str)}
    hosts = [h for h in bh if h not in shops or shops[h].get("country") == SV0_MARKET]
    if not hosts:
        raise _Refused("market")
    kept = set(hosts)
    return [o for o in offers if o["host"] in kept], hosts, shops


def _live_refused(dh: Any, slot: Dict[str, Any], host: str) -> bool:
    """True when the live result rules the stored offer's shop out: the shop whose live price is
    hidden, or (SV0c) the exact shop whose listing was out of stock."""
    if slot["live_host"] and _same_shop(dh, slot["live_host"], host):
        return True
    return bool(slot.get("oos_host")) and dh.normalize_host(host) == slot["oos_host"]


def _once_more(ps: Any, dh: Any, client: Any, slot: Dict[str, Any], now: datetime, word: str
               ) -> Tuple[Optional[Dict[str, Any]], str]:
    """SV0-APOSTROPHE: the second look, as without that switch; word: the refusal that led to it. Nothing that the
    first one has left in the slot has a say in it, or in what is told of it."""
    for mark in SV0_MARKS:
        slot.pop(mark, None)
    slot.update(held={}, again=word)
    return _judge_slot(ps, dh, client, slot, now)


def _of_one_listing(dh: Any, slot: Dict[str, Any], got: Tuple[Optional[Dict[str, Any]], str], tried: Optional[Tried]
                    ) -> bool:
    """SV0-APOSTROPHE: whether a slot has no price because one of the last checks refuses it, and for no doubt. tried:
    where the order of PRICE-LOWEST gave this answer, its list: a price that the order has passed over as too far is
    such a doubt, also behind a refused one whose word the slot then has. Without the order no other price was asked."""
    if got[0] is not None or got[1] not in SV0_OF_ONE:
        return False
    if not tried:
        return True
    live, rest = _left(dh, slot, tried)
    return not any(price is not None and host not in live and _far(amount, rest)
                   for host, amount, price, _word in tried[0])


def _judge_slot(ps: Any, dh: Any, client: Any, slot: Dict[str, Any], now: datetime) -> Tuple[Optional[Dict[str, Any]], str]:
    """One eligible slot: the queries Q1 to Q6 and the rules. (the price or None,
    the reason). A malformed response raises (the whole read is then a fault)."""
    # SV0-APOSTROPHE: the second time, and after a fault of the key, as without that switch
    one_sign = "wide" in slot["ask"] and not {"again", "key_fault"} & slot.keys()
    ask = slot["ask"] if one_sign else slot.get("typed", slot["ask"])
    if isinstance(ask, str):
        return None, ask
    again = SV0_BY_TEXT if one_sign and "typed" in slot else frozenset()  # the refusals that a second time follows
    groups = _alias_groups(ps)
    try:
        wider = slot if one_sign else None
        q1 = _found(client, "name", ask, wider)
        q2 = _found(client, "id", ask, wider)
        if q1 is None or q2 is None:
            raise _Refused("too_many")
        rows, bad_rows = _parse_rows(q1 + q2)
        if one_sign:
            with _key_faults():
                again |= _one_sign(rows, ask["filter"])
            if "typed" in slot and "narrowed" in slot:  # the search has left out what it finds as typed
                again |= {"no_candidate"}
        for row in rows:
            whole, head, group = _brand_parts(ps, row["brand"])
            row.update(whole=whole, head=head, group=group, name_run=_tokens(ps, row["name"]))
            col = row["audience"]
            row["col_aud"] = "none" if col is None else (col if col in ("men", "women", "unisex") else "both")
        plain, reading, keys = ask, None, {}
        if slot.get("by_key"):  # CK2b-P2-6
            if "key_fault" not in slot:
                ask = _by_key(ask, rows, bad_rows)
            reading, keys, slot["held"] = ask.get("reading"), ask.get("keys", {}), ask.get("held", {})
            if again and reading is None:
                raise _Refused(R_KEY_OPEN)
        try:
            chosen, no_house, word_rule = _choose(ps, rows, ask)
        except _Refused as refusal:
            if reading is None or refusal.reason != "house_ambiguous":
                raise
            # another shop files it under its own brand: the word lists leave that row out
            ask, reading, slot["held"] = plain, None, {}
            for row in rows:
                row["group"] = row["own_group"]
            # SV0-APOSTROPHE: where a text or the search reads otherwise, they can only tell a second house too;
            # any other answer of theirs is the one without that switch
            try:
                chosen, no_house, word_rule = _choose(ps, rows, ask)
            except _Refused as doubt:
                if again and doubt.reason != "house_ambiguous":
                    raise _Refused(R_KEY_OPEN) from None
                raise
            if again:
                raise _Refused(R_KEY_OPEN)
        _rule_f(ps, chosen, ask, no_house)
        # SV0-APOSTROPHE: a name that is one word only because one sign joins it
        if again and any(row["asked_core"] <= slot.get("joined", frozenset()) for row in chosen):
            again |= {"asked_core_short"}
        # C4: a one-word core W stands as a whole token in no product name of another
        # house group among every row Q1 and Q2 returned (a malformed row is a doubt), and
        # the group is a known house (rule (d)).
        known_groups = {frozenset(k) for k in ask["known"]}
        word_unique: Dict[str, bool] = {}
        for row in chosen:
            unique = False
            if (word_rule and len(row["asked_core"]) == 1 and not bad_rows
                    and row["group"] in known_groups):
                word = next(iter(row["asked_core"]))
                unique = not any(r["group"] != row["group"] and word in set(_tokens(ps, r["name"]))
                                 for r in rows)
            word_unique[row["id"]] = unique
        ids = sorted(r["id"] for r in chosen)
        beside: set = set()
        if reading is not None:  # CK2b-P2-6: the same read takes in the products that tell more of these
            with _key_faults():
                beside = {other for i in ids for other in reading.beside(i)}
                ids = sorted({*ids, *beside, *(twin for i in ids for twin in reading.twins(i))})
        same: set = set()
        if keys:  # CK2b-P2-6: every product row of these bottles, for their other sizes (_pack)
            asked_keys = {keys[r["id"]] for r in chosen}
            same = {i for i in keys if keys[i] in asked_keys}
            ids = sorted({*ids, *same})
        q3 = _data(client.table(SV0_VARIANTS_TABLE).select(SV0_VARIANT_COLUMNS)
                   .in_("product_id", ids).limit(SV0_VARIANT_ROWS_LIMIT).execute())
        if len(q3) >= SV0_VARIANT_ROWS_LIMIT:
            raise _Refused("too_many")
        by_id = {r["id"]: r for r in chosen}
        matched: Dict[str, Dict[str, Any]] = {}
        conc_off = False
        for v in q3:
            if not isinstance(v, dict) or not isinstance(v.get("id"), str) or v.get("product_id") not in by_id:
                continue
            size, vconc = v.get("size_ml"), v.get("concentration")
            if isinstance(size, bool) or not isinstance(size, int) or size != ask["size"]:
                continue
            if vconc is not None and vconc != ask["conc"]:
                conc_off = True
                continue
            matched[v["id"]] = by_id[v["product_id"]]
        if not matched:
            raise _Refused("conc_mismatch" if conc_off else "no_variant_size")
        vids = sorted(matched)
        product_of: Dict[str, Any] = {}
        heard: set = set()
        sold: set = set()
        if reading is not None:  # CK2b-P2-6: also the offers of the products that may not answer
            sizes = [v for v in q3 if isinstance(v, dict) and isinstance(v.get("id"), str)]
            product_of = {v["id"]: v.get("product_id") for v in sizes}
            sizes = [v for v in sizes if v.get("size_ml") == ask["size"]]
            heard = {v["id"] for v in sizes if v.get("product_id") in beside}
            sold = {v.get("product_id") for v in sizes if v.get("concentration") in (None, ask["conc"])}
            vids = sorted({*matched, *heard})
        bottles: Dict[str, Tuple[str, Optional[int]]] = {}
        small: set = set()
        if same:  # CK2b-P2-6: the same read takes in the smaller sizes of the same bottles (_pack)
            with _in_doubt(slot):
                bottles = {v["id"]: (keys[v["product_id"]], v.get("size_ml")) for v in q3
                           if isinstance(v, dict) and isinstance(v.get("id"), str) and v.get("product_id") in same}
                small = _smaller(bottles, ask["size"])
            vids = sorted({*vids, *small})
        since = _iso_z(now - timedelta(days=SV0_OFFER_LOOKBACK_DAYS))
        q4 = _data(client.table(SV0_OFFERS_TABLE).select(SV0_OFFER_COLUMNS).in_("variant_id", vids)
                   .gte(SV0_SEEN_COLUMN, since).limit(SV0_OFFER_ROWS_LIMIT).execute())
        if len(q4) >= SV0_OFFER_ROWS_LIMIT:
            raise _Refused("pack_unread" if small else "too_many")
        read = [o for o in (_parse_offer(r) for r in q4) if o is not None]
        if small and len(read) < len(q4):  # CK2b-P2-6: a smaller size's price may be among the lost ones
            raise _Refused("pack_unread")
        offers = [o for o in read if o["variant_id"] in matched]
        if reading is not None:  # CK2b-P2-6
            with _key_faults():
                offers = _said(dh, reading, read, product_of, {*matched, *heard}, sold)
            slot["held"]["address_silent"] = sum(o["page"] == "address_silent" for o in offers)
            if offers and slot["by_key"] != SV0_KEY_SILENT:
                offers = [o for o in offers if not o["silent"]]
                if not offers:
                    raise _Refused(R_ONLY_SILENT)
        if not offers:
            raise _Refused("no_offer")
        hosts = sorted({o["host"] for o in offers})
        shops: Optional[Dict[str, Dict[str, Any]]] = None
        if len(hosts) > SV0_MAX_SHOPS and _market_bound_on():
            offers, hosts, shops = _served_market(client, offers)  # SV0-MKT
        for weaker in ("silent", "unsaid"):  # CK2b-P2-6: then without the silent ones, then also without "unisex"
            if len(hosts) > SV0_MAX_SHOPS and reading is not None:
                offers = [o for o in offers if not o[weaker]]
                hosts = sorted({o["host"] for o in offers})
        if len(hosts) > SV0_MAX_SHOPS or not hosts:
            raise _Refused("too_many")
        if shops is None:
            q5 = _data(client.table(SV0_MERCHANTS_TABLE).select(SV0_MERCHANT_COLUMNS)
                       .in_("host", hosts).limit(SV0_MERCHANT_ROWS_LIMIT).execute())
            shops = {s["host"]: s for s in q5 if isinstance(s, dict) and isinstance(s.get("host"), str)}
        shop_newest: Dict[str, Optional[datetime]] = {}
        for host in hosts:
            q6 = _data(client.table(SV0_OFFERS_TABLE).select(SV0_SEEN_COLUMN).eq("merchant_id", host)
                       .order(SV0_SEEN_COLUMN, desc=True).limit(1).execute())
            first = q6[0] if q6 and isinstance(q6[0], dict) else {}
            shop_newest[host] = _ts(first.get(SV0_SEEN_COLUMN))
        ctx = {"now": now, "ask": ask, "groups": groups, "rows_by_variant": matched,
               "no_house": no_house, "word_rule": word_rule, "word_unique": word_unique}
        if slot.get("by_key"):  # CK2b-P2-6
            if "key_fault" not in slot:  # after a fault nothing here goes by the key
                ctx.update(plain=None if reading is None else plain, packs=(slot, read, bottles))
            # for a count's line; of a page under two titles the one that says more: its shop shows no other
            slot["said"] = {o["url"]: o.get("unsaid", 0) for o in sorted(offers, key=lambda o: -o.get("unsaid", 0))}
        winner, reason = _offer_verdict(ps, dh, offers, shops, shop_newest, ctx)
        if winner is None:
            raise _Refused(reason)
        if again:  # SV0-APOSTROPHE: _read_store and _take_early ask for it
            slot["wider"] = True
        mode = _lowest_mode()
        if mode == SV0_LOWEST_APPLY:  # PRICE-LOWEST
            with _on_its_own("not ordered"):  # then on to the price of today
                tried = _tried(ps, dh, slot, (offers, shops, shop_newest), ctx)
                first = _first_shown(dh, slot, tried)[:2]
                slot["tried"] = tried  # SV0-EARLY: the step picks from the same order
                return first
        if mode == SV0_LOWEST_DRY:
            with _on_its_own("not counted"):
                slot["counted"] = _tried(ps, dh, slot, (offers, shops, shop_newest), ctx)
        slot["winner_host"] = winner["host"]  # SV0-EARLY: the step asks _live_refused with it
        if ctx.get("plain") is not None:  # CK2b-P2-6
            with _on_its_own("not asked twice"):  # then on to the price as it came
                asked = slot.get("counted") or _tried(ps, dh, slot, (offers, shops, shop_newest), ctx)
                today = _of_today(dh, slot, asked)
                slot["asked"] = asked  # SV0-EARLY: the step asks again
                return today
        if _live_refused(dh, slot, winner["host"]):
            raise _Refused("live_refused_same_shop")
        return _last_checks(ps, slot, winner, ctx)  # never a fallback to another shop
    except _Refused as refusal:
        if refusal.reason in again:
            return _once_more(ps, dh, client, slot, now, refusal.reason)
        return None, refusal.reason
    except _KeyFault as fault:  # CK2b-P2-6: this slot once more, by the word lists
        _key_failed(slot, str(fault))
        return _judge_slot(ps, dh, client, slot, now)


def _key_failed(slot: Dict[str, Any], fault: str) -> None:
    slot["key_fault"] = fault
    if _key_answers():  # a count has it in its line
        logger.warning("[SV0K] reading failed: %s", fault)


@contextlib.contextmanager
def _in_doubt(slot: Dict[str, Any]) -> Iterator[None]:
    """CK2b-P2-6: a fault in the look at the packs. In doubt a price stays hidden."""
    try:
        yield
    except Exception as exc:  # noqa: BLE001 - whatever it was
        _key_failed(slot, type(exc).__name__)
        raise _Refused("pack_unread") from exc


def _smaller(bottles: Dict[str, Tuple[str, Optional[int]]], size: int) -> set:
    """CK2b-P2-6: the size rows that fit into the asked size two times or more."""
    from app.services import stored_price_key

    return {i for i, (_key, ml) in bottles.items() if stored_price_key.multiple(size, ml)}


def _pack(offer: Dict[str, Any], read: List[Dict[str, Any]],
          bottles: Dict[str, Tuple[str, Optional[int]]]) -> Optional[str]:
    """CK2b-P2-6: why a price that may be shown may be the one of a pack that does not say so; None
    where nothing speaks for it. bottles: the key and the size of the size rows that may answer, and
    of their smaller sizes."""
    from app.services import stored_price_key

    shown, *others = [
        stored_price_key.Stored(*bottles[o["variant_id"]], o["host"], o["currency"], o["amount"], o["lvs"])
        for o in [offer, *(o for o in read if o["variant_id"] in bottles)]]
    return stored_price_key.unsaid_pack(shown, others)


def _held_back(offer: Dict[str, Any], slot: Dict[str, Any], read: List[Dict[str, Any]],
               bottles: Dict[str, Tuple[str, Optional[int]]]) -> Optional[str]:
    """CK2b-P2-6: _pack of a price that came through, counted and named in a line."""
    with _in_doubt(slot):
        why = _pack(offer, read, bottles)
    if why is not None:
        slot["held"][why] = slot["held"].get(why, 0) + 1
        if _key_answers():  # a count has it in its line
            logger.info("[SV0K] refused: %s", why)
    return why


def _last_checks(ps: Any, slot: Dict[str, Any], offer: Dict[str, Any], ctx: Dict[str, Any]
                 ) -> Tuple[Optional[Dict[str, Any]], str]:
    """The last checks of an offer that came through, but for the live result: (its price, the word)
    or (None, the reason)."""
    row, size = ctx["rows_by_variant"][offer["variant_id"]], ctx["ask"]["size"]
    # The stored title is shipped as the price's title: it may name no size other
    # than the asked one (two sizes always refuse).
    title_sizes = _sizes(ps, row["name"])
    if title_sizes and title_sizes != {size}:
        return None, "title_size"
    price = _shape(offer, row, size)
    try:
        showable = ps.is_price_showable(slot["full_name"], dict(price), slot["category"],
                                        enforce_correctness=True)
    except Exception:  # noqa: BLE001 - a fault in the display check refuses the fill
        showable = False
    if not showable:
        return None, "not_showable"
    if offer.get("silent"):  # CK2b-P2-6
        return price, R_SERVED_SILENT
    old = (ctx["now"] - offer["seen"]).total_seconds() > SV0_MAX_AGE_SECONDS  # PRICE-LIFE
    return price, R_SERVED_OLD if old else R_SERVED


def _shape(offer: Dict[str, Any], row: Dict[str, Any], size: int) -> Dict[str, Any]:
    """3e: the price dict, the marks kept for the write-back guards."""
    return {
        "amount": float(offer["amount"]), "currency": SV0_CURRENCY, "retailer": offer["host"],
        "url": offer["url"], "source_method": SV0_SOURCE_METHOD, "estimated": False,
        "title": row.get("title", row["name"]), "size": "%dml" % size, "in_stock": True,
        "as_of": _iso_z(offer["seen"]), "_cached": True, "_cache_source": SV0_CACHE_SOURCE,
    }


def _read_store(client: Any, plan: Dict[str, Any]) -> Dict[int, Tuple[Optional[Dict[str, Any]], str]]:
    """THE READ (worker thread): every planned slot judged in turn."""
    ps, dh = _ps(), _dh()
    out: Dict[int, Tuple[Optional[Dict[str, Any]], str]] = {}
    for slot in plan["slots"]:
        got = _judge_slot(ps, dh, client, slot, plan["now"])
        if slot.get("wider") and _of_one_listing(dh, slot, got, slot.get("tried")):  # SV0-APOSTROPHE
            got = _once_more(ps, dh, client, slot, plan["now"], got[1])
        out[slot["i"]] = got
    return out


def _guarded_read(client: Any, plan: Dict[str, Any]) -> Tuple[str, Any]:
    """Runs in the worker; never raises; releases its in-flight place when it ENDS."""
    try:
        return "ok", _read_store(client, plan)
    except Exception as exc:  # noqa: BLE001 - the step's result is today's data
        return "fault", type(exc).__name__
    finally:
        with _INFLIGHT_LOCK:
            _INFLIGHT["n"] = max(0, _INFLIGHT["n"] - 1)


# --------------------------------------------------------------------------- SV0-EARLY: the early read
def _early_slot(ps: Any, i: int, product: Any, query: Any, explicit_pair: Any) -> Optional[Dict[str, Any]]:
    """The slot as the step will ask it, from the typed product alone (the full name is built as
    the product data builds it; the live result is not known yet); None for a camera product and
    for a text that asks for no one product."""
    if not isinstance(product, dict) or "_vision" in product:
        return None
    raw, own_text, _why = _raw_text(i, product, query, explicit_pair)
    if raw is None:
        return None
    by_key = _key_answers()
    try:
        question = _question(ps, product, raw, own_text, query, by_key)
    except _Refused:
        return None
    from app.services.text_sanitize import dedup_brand_name

    name = product.get("name", "")
    full_name = dedup_brand_name(product.get("brand", ""), f"{name} {product.get('variant') or ''}".strip())
    return {"i": i, **question, "live_host": "", "oos_host": "", "full_name": full_name or name or "",
            "category": SV0_CATEGORY, "by_key": by_key}


def _early_done(place: Dict[str, bool]) -> None:
    """Gives one early read's place back, once."""
    with _EARLY_LOCK:
        if place.pop("held", False):
            _EARLY_INFLIGHT["n"] = max(0, _EARLY_INFLIGHT["n"] - 1)


def _early_work(slot: Dict[str, Any], now: datetime, place: Dict[str, bool]) -> Tuple[str, Any]:
    """One slot's early read (worker thread); never raises; gives its place back when it ENDS."""
    try:
        if not place:  # its start was reported as failed: the step reads
            return "fault", "NotStarted"
        return "ok", _read_store(_early_client(), {"now": now, "slots": [slot]})[slot["i"]]
    except BaseException as exc:  # noqa: BLE001 - a worker thread: no fault of it may reach a compare
        return "fault", type(exc).__name__
    finally:
        _early_done(place)


def _not_started(exc: BaseException) -> None:
    """The one line of a start that failed; where that line fails too, nothing leaves the start."""
    with contextlib.suppress(Exception):
        logger.warning("[SV0E] not started: %s", type(exc).__name__)


def begin_early_read(products: Any, *, query: Any, explicit_pair: Any, region: Any, category: Any) -> Any:
    """SV0-EARLY: start the store read of each typed slot beside the live search. Returns the
    handle ``fill_missing_prices`` takes as ``early``, or None when no slot wanted one. Never
    raises and never waits; the answers live in the handle, so in this compare alone."""
    if not _switch_on() or not _early_read_on():
        return None
    try:
        return _start_early(products, query=query, explicit_pair=explicit_pair, region=region, category=category)
    except Exception as exc:  # noqa: BLE001 - the step then reads as before
        _not_started(exc)
        return None


def _start_early(products: Any, *, query: Any, explicit_pair: Any, region: Any, category: Any) -> Any:
    if region != SV0_REGION or category != SV0_CATEGORY:
        return None
    if not isinstance(products, (list, tuple)) or len(products) < 2:
        return None
    ps = _ps()
    slots = [_early_slot(ps, i, products[i], query, explicit_pair) for i in (0, 1)]
    early: Dict[str, Any] = {"t0": _monotonic(), "jobs": {}, "full": 0}
    now, loop = _now(), asyncio.get_running_loop()
    for slot in slots:
        if slot is None:
            continue
        with _EARLY_LOCK:
            full = _EARLY_INFLIGHT["n"] >= SV0_MAX_EARLY_INFLIGHT
            if not full:
                _EARLY_INFLIGHT["n"] += 1
        if full:
            early["full"] += 1
            continue
        place = {"held": True}
        try:
            future = loop.run_in_executor(None, contextvars.copy_context().run, _early_work, slot, now, place)
        except BaseException as exc:
            _early_done(place)
            if not isinstance(exc, Exception):
                raise
            _not_started(exc)  # the other slot goes on
            continue
        early["jobs"][slot["i"]] = {"slot": slot, "future": future, "state": "unused"}
    return early if early["jobs"] or early["full"] else None


def _early_outcome(job: Dict[str, Any]) -> Tuple[str, Any]:
    """('ok', the slot's answer), ('fault', the type name) or ('running', None)."""
    future = job["future"]
    if not future.done():
        return "running", None
    return ("fault", "CancelledError") if future.cancelled() else future.result()


def _take_early(dh: Any, slot: Dict[str, Any], job: Dict[str, Any], reasons: List[str],
                served: Dict[int, Dict[str, Any]]) -> bool:
    """True when the early answer settles the slot: its price, or its reason, under the live result."""
    status, got = _early_outcome(job)
    if status != "ok":
        return False
    host, tried, asked = (job["slot"].get(mark) for mark in ("winner_host", "tried", "asked"))
    if tried:  # PRICE-LOWEST
        got = None
        with _on_its_own("not ordered"):
            got = _first_shown(dh, slot, tried)[:2]
        if got is None:  # then the price of today, as after such a fault in the step's own read
            with _on_its_own("not ordered"):
                got = _of_today(dh, slot, tried)
            tried, asked = None, tried
        if got is None:
            return False  # the step reads itself
    elif host and _live_refused(dh, slot, host):
        got = (None, "live_refused_same_shop")
    elif job["slot"].get("asked"):  # CK2b-P2-6: now that the live result is known
        with _on_its_own("not asked twice"):
            got = _of_today(dh, slot, job["slot"]["asked"])
    if job["slot"].get("wider") and _of_one_listing(dh, slot, got, tried):
        return False  # SV0-APOSTROPHE: refused only now that the live result is known: the step reads itself, and twice
    _settle(slot["i"], got, reasons, served, job["slot"].get("said"))
    given = tried or asked
    if given and given[4]:  # CK2b-P2-6: the store key reads
        _say_hidden(dh, slot, tried, asked, reasons[slot["i"]])
    if job["slot"].get("again"):  # SV0-APOSTROPHE
        _say_again(job["slot"])
    _log_lowest(dh, slot, tried or job["slot"].get("counted"))
    job["state"] = "used"
    return True


def _from_early(dh: Any, early: Dict[str, Any], slots: List[Dict[str, Any]], eligible: Dict[int, str],
                reasons: List[str], served: Dict[int, Dict[str, Any]]) -> Tuple[Dict[int, str], Dict[int, Any]]:
    """Take every finished early answer to the same question. (the slots still open; the running
    early reads to wait for: only when EVERY open slot with a clear question has a young one, so
    the step waits for the early reads or reads itself, never both)."""
    rest, waits, unanswered = dict(eligible), {}, 0
    for slot in slots:
        i = slot["i"]
        job = early["jobs"].get(i)
        if job is not None and any(job["slot"].get(key) != slot.get(key)
                                   for key in ("ask", "typed", "full_name", "category", "by_key")):
            job["state"], job = "other", None  # another question
        if job is not None and _take_early(dh, slot, job, reasons, served):
            del rest[i]
            continue
        unanswered += 1
        if job is not None and _early_outcome(job)[0] == "running":
            job["state"] = "late"
            if _monotonic() - early["t0"] <= SV0_EARLY_MAX_AGE_SECONDS:
                waits[i] = (slot, job)
    return rest, (waits if len(waits) == unanswered else {})


async def _wait_early(dh: Any, waits: Dict[int, Any], reasons: List[str],
                      served: Dict[int, Dict[str, Any]]) -> List[int]:
    """The wait for the running early reads, under the one bound of the step's own read. Returns the
    slots whose early read failed in it: the step reads those itself."""
    await asyncio.wait([job["future"] for _slot, job in waits.values()], timeout=SV0_TIMEOUT_SECONDS)
    failed = []
    for i, (slot, job) in waits.items():
        if _take_early(dh, slot, job, reasons, served):
            continue
        reasons[i] = "read_failed" if job["future"].done() else "timeout"
        if job["future"].done():
            failed.append(i)
    if "timeout" in reasons:
        logger.warning("[SV0] read failed: %s", "TimeoutError")
    return failed


def _log_early(early: Dict[str, Any]) -> None:
    """The line of numbers, once per compare that reached the step with a handle."""
    count = {"used": 0, "unused": 0, "late": 0, "other": 0, "fault": 0}
    for job in early["jobs"].values():
        status, got = _early_outcome(job)
        if status == "fault":
            logger.warning("[SV0E] read failed: %s", got)
        count["fault" if status == "fault" else job["state"]] += 1
    logger.info("[SV0E] started=%d used=%d unused=%d late=%d other=%d full=%d fault=%d", len(early["jobs"]),
                count["used"], count["unused"], count["late"], count["other"], early["full"], count["fault"])


# --------------------------------------------------------------------------- CK2b-P2-6: the count (dry)
class _Timed:
    """The count's client: no query starts once its time is up."""

    def __init__(self, client: Any, until: float) -> None:
        self._client, self._until = client, until

    def table(self, name: str) -> Any:
        if _monotonic() > self._until:
            raise TimeoutError
        return self._client.table(name)


def _no_count(exc: BaseException) -> None:
    """The line of a count that did not start; where that line fails too, nothing leaves here."""
    with contextlib.suppress(Exception):
        logger.warning("[SV0K] not started: %s", type(exc).__name__)


def _count_plan(eligible: Dict[int, str], products: Any, product_data: Any, reasons: List[str],
                served: Dict[int, Dict[str, Any]], query: Any, explicit_pair: Any) -> Optional[Dict[str, Any]]:
    """What a count needs, taken BEFORE the writes: copies of the slots that the step has an answer
    for, and that answer. None where there is none. Never raises."""
    try:
        wanted = {i: live_host for i, live_host in eligible.items() if reasons[i] not in SV0_NO_ANSWER}
        if not wanted:
            return None
        return {"eligible": wanted, "products": {i: dict(products[i]) for i in wanted},
                "product_data": {i: dict(product_data[i]) for i in wanted}, "reasons": list(reasons),
                "served": {i: (price["retailer"], price["amount"]) for i, price in served.items()},
                "query": query, "explicit_pair": explicit_pair, "now": _now(), "t0": _monotonic()}
    except Exception as exc:  # noqa: BLE001 - the step's answer goes on
        _no_count(exc)
        return None


def _start_count(plan: Dict[str, Any]) -> None:
    """Starts the count in a thread of its own, so that it holds no thread of the app's pool either.
    Without a place it is left out ("busy"). Never raises and never waits."""
    try:
        with _INFLIGHT_LOCK:
            live = _INFLIGHT["n"]
        with _EARLY_LOCK:
            live += _EARLY_INFLIGHT["n"]
        if live >= SV0_MAX_INFLIGHT or not _COUNT_PLACE.acquire(blocking=False):
            _log_count(plan, [], dict.fromkeys(plan["eligible"], (None, "busy")), R_SHOWN, 0)
            return
        try:
            threading.Thread(target=contextvars.copy_context().run, args=(_count, plan), name="sv0-count",
                             daemon=True).start()
        except BaseException:
            _COUNT_PLACE.release()
            raise
    except Exception as exc:  # noqa: BLE001 - the step's answer stands
        _no_count(exc)


def _count(plan: Dict[str, Any]) -> None:
    """The count (its own thread): the same slots judged as ``apply_silent`` judges them, on the early reads'
    client, within its own time. No fault of it reaches a compare; it gives its place back when it ENDS."""
    slots, got, fault = [], {}, R_SHOWN
    try:
        slots = _slots(_ps(), _dh(), plan["eligible"], plan["products"], plan["product_data"], plan["query"],
                       plan["explicit_pair"], [R_SHOWN, R_SHOWN], SV0_KEY_SILENT)
        if not slots:
            return  # the question is not clear: the step has read nothing either
        until = plan["t0"] + SV0_COUNT_SECONDS * len(slots)
        got = _read_store(_Timed(_early_client(), until), {"now": plan["now"], "slots": slots})
        if _monotonic() > until:
            raise TimeoutError
    except BaseException as exc:  # noqa: BLE001 - a thread of its own: nothing may leave it
        fault = type(exc).__name__
        got = {i: (None, "timeout" if isinstance(exc, TimeoutError) else "read_failed") for i in plan["eligible"]}
    finally:
        _COUNT_PLACE.release()
    with contextlib.suppress(Exception):
        _log_count(plan, slots, got, fault, int(max(0.0, _monotonic() - plan["t0"]) * 1000))


def _log_count(plan: Dict[str, Any], slots: List[Dict[str, Any]], got: Dict[int, Any], fault: str, ms: int) -> None:
    """The count's one line: fixed words and whole numbers. SV0-APOSTROPHE: and one for each second look."""
    by_slot = {slot["i"]: slot for slot in slots}
    words: List[Any] = []
    twice: List[str] = []
    for i in (0, 1):
        price, why = got.get(i, (None, R_SHOWN))
        mine = by_slot.get(i, {})
        tried, asked = mine.get("tried"), mine.get("asked")
        given = tried or asked
        twice.append(_twice(_dh(), mine, tried, asked, why) if given and given[4] else R_SHOWN)
        today = plan["served"].get(i)
        same: Any = R_SHOWN
        if price is not None and today is not None:
            same = int((price["retailer"], price["amount"]) == today)
        words += [plan["reasons"][i], why, same, R_SHOWN if price is None else by_slot[i]["said"][price["url"]]]
    held = [sum(slot.get("held", {}).get(word, 0) for slot in slots) for word in SV0_KEY_HELD]
    if fault == R_SHOWN:
        fault = next((slot["key_fault"] for slot in slots if "key_fault" in slot), R_SHOWN)
    logger.info("[SV0K] r0=%s k0=%s same0=%s unsaid0=%s r1=%s k1=%s same1=%s unsaid1=%s gender_not_asked=%d "
                "address_silent=%d strength_by_gender=%d pack_price=%d pack_unread=%d fault=%s ms=%d "
                "twice0=%s twice1=%s", *words, *held, fault, ms, *twice)
    for slot in slots:
        if slot.get("again") and got[slot["i"]][1] not in SV0_NO_ANSWER:
            _say_again(slot)


# --------------------------------------------------------------------------- the entry
async def fill_missing_prices(product_data: Any, products: Any, *, query: Any, explicit_pair: Any,
                              region: Any, category: Any, deadline: Any, early: Any = None) -> None:
    # The switch is read FIRST: off returns before any other work (no import, no
    # clock, no log, no read). Every caught fault leaves product_data as it was; a
    # cancellation propagates (only Exception is caught).
    if not _switch_on():
        return
    try:
        try:
            await _fill(product_data, products, query=query, explicit_pair=explicit_pair, region=region,
                        category=category, deadline=deadline, early=early)
        finally:
            if early is not None:
                with contextlib.suppress(Exception):  # only a line: a compare that is cut stays cut
                    _log_early(early)
    except Exception as exc:  # noqa: BLE001 - today's result on any fault
        logger.warning("[SV0] read failed: %s", type(exc).__name__)


def _slots(ps: Any, dh: Any, eligible: Dict[int, str], products: Any, product_data: Any, query: Any,
           explicit_pair: Any, reasons: List[str], counts: str = "") -> List[Dict[str, Any]]:
    """The eligible slots with one clear question; the others get their reason. counts: the word by which a
    count judges them, else the switch's."""
    slots = []
    for i, live_host in sorted(eligible.items()):
        product, pd = products[i], product_data[i]
        raw, own_text, why = _raw_text(i, product, query, explicit_pair)
        if raw is None:
            reasons[i] = why or "no_text"
            continue
        by_key = counts or _key_answers()
        try:
            question = _question(ps, product, raw, own_text, query, by_key)
        except _Refused as refusal:
            reasons[i] = refusal.reason
            continue
        oos_host, why = _stock_evidence(dh, pd, question["ask"])  # SV0c
        if why:
            reasons[i] = why
            continue
        slots.append({"i": i, **question, "live_host": live_host, "oos_host": oos_host,
                      "full_name": pd.get("full_name") or pd.get("name") or "",
                      "category": pd.get("category"), "by_key": by_key})
    return slots


def _say_again(slot: Dict[str, Any]) -> None:
    """SV0-APOSTROPHE: one line for an answer that came from a second look: the word that led to it. Called once a
    slot, where its answer is settled, and only for a slot that has the mark."""
    logger.info("[SV0K] again: %s", slot["again"])


def _settle(i: int, got: Any, reasons: List[str], served: Dict[int, Dict[str, Any]],
            said: Optional[Dict[str, int]] = None) -> None:
    """One slot's answer: its reason, and its price when it is served. said: how each listing answers the
    question by the store key (CK2b-P2-6)."""
    if not (isinstance(got, tuple) and len(got) == 2 and isinstance(got[1], str)):
        reasons[i] = "read_failed"
        return
    price, why = got
    if isinstance(price, dict) and why in (R_SERVED, R_SERVED_OLD, R_SERVED_SILENT):
        served[i] = price
        unsaid = (said or {}).get(price["url"], 0)
        if unsaid:
            logger.info("[SV0K] shown: unsaid=%d", unsaid)
    reasons[i] = why


async def _fill(product_data: Any, products: Any, *, query: Any, explicit_pair: Any, region: Any,
                category: Any, deadline: Any, early: Any = None) -> None:
    t0 = _monotonic()
    if not isinstance(product_data, list) or not isinstance(products, (list, tuple)):
        return
    if len(product_data) < 2 or len(products) < 2:
        return
    ps, dh = _ps(), _dh()
    reasons: List[str] = [R_SHOWN, R_SHOWN]
    eligible: Dict[int, str] = {}
    for i in (0, 1):
        ok, why, live_host = _eligibility(ps, dh, region, category, products[i], product_data[i])
        if ok:
            eligible[i] = live_host
        else:
            reasons[i] = why or R_SHOWN
    served: Dict[int, Dict[str, Any]] = {}
    if not eligible:
        # no read; the line only when a slot is refused by a 3a rule the spec names
        if any(r in SV0_LOGGED_REFUSALS for r in reasons):
            logger.info("[SV0] slots=0 served=0 r0=%s r1=%s ms=%d", reasons[0], reasons[1],
                        int(max(0.0, _monotonic() - t0) * 1000))
        return

    def _log() -> None:
        ms = int(max(0.0, _monotonic() - t0) * 1000)
        logger.info("[SV0] slots=%d served=%d r0=%s r1=%s ms=%d", len(eligible), len(served),
                    reasons[0], reasons[1], ms)

    rest: Dict[int, str] = eligible
    waits: Dict[int, Any] = {}
    if early is not None:
        await asyncio.sleep(0)  # an answer that has just ended is handed over on the loop's next turn
        # the same preparation as below, its reasons kept aside: a slot it refuses stays open
        asked = _slots(ps, dh, eligible, products, product_data, query, explicit_pair, [R_SHOWN, R_SHOWN])
        rest, waits = _from_early(dh, early, asked, eligible, reasons, served)
    if rest:
        try:
            await _read_now(ps, dh, rest, waits, products, product_data, query=query, explicit_pair=explicit_pair,
                            deadline=deadline, reasons=reasons, served=served)
        except Exception as exc:  # noqa: BLE001 - a price the early read already gave stays
            if not served:
                raise
            for i in rest:
                reasons[i] = "read_failed"
            logger.warning("[SV0] read failed: %s", type(exc).__name__)
    _log()
    count = None
    if _key_mode() == SV0_KEY_DRY:
        count = _count_plan(eligible, products, product_data, reasons, served, query, explicit_pair)
    # every write after the read returned whole, and nothing after the writes but the start of a count
    for i, price in served.items():
        pd = product_data[i]
        pd["price"] = price
        pd["best_price"] = price["amount"]
        pd["currency"] = SV0_CURRENCY
        pd["retailer"] = price["retailer"]
        # the slot's price is now shown: the stale pend reasons of the live path go (their
        # only reader is the builder's diagnostic harvest; no write-back guard reads them)
        pd.pop(SV0_PRESCORING_STASH, None)
        pd.pop(SV0_REGION_STASH, None)
        pd.pop(SV0_SIZE_PEND_STASH, None)  # SV0c: read by this step only
    if count is not None:
        _start_count(count)


async def _read_now(ps: Any, dh: Any, eligible: Dict[int, str], waits: Dict[int, Any], products: Any,
                    product_data: Any, *, query: Any, explicit_pair: Any, deadline: Any, reasons: List[str],
                    served: Dict[int, Dict[str, Any]]) -> None:
    """The step's own read of the open slots (``waits``: first the wait for their early reads, then
    only the slots whose early read failed in it, in what is left of the bound)."""
    bound = SV0_TIMEOUT_SECONDS
    if deadline is not None:
        try:
            residual = float(deadline) - _monotonic()
        except (TypeError, ValueError):
            residual = -1.0
        if not residual >= SV0_MIN_RESIDUAL_SECONDS:
            for i in eligible:
                reasons[i] = "no_time"
            return
    if waits:
        # the open slots without a running early read have no clear question: their reasons only
        _slots(ps, dh, {i: host for i, host in eligible.items() if i not in waits}, products, product_data,
               query, explicit_pair, reasons)
        began = _monotonic()
        failed = await _wait_early(dh, waits, reasons, served)
        for i in [i for i in eligible if i not in failed]:
            del eligible[i]  # settled
        bound -= _monotonic() - began
        if not eligible or bound <= 0:
            return
    with _INFLIGHT_LOCK:
        busy = _INFLIGHT["n"] >= SV0_MAX_INFLIGHT
    if busy:
        for i in eligible:
            reasons[i] = "busy"
        return
    now = _now()
    slots = _slots(ps, dh, eligible, products, product_data, query, explicit_pair, reasons)
    if not slots:
        return
    client = _admin_client()
    if client is None:
        raise RuntimeError("no service-role client")
    loop = asyncio.get_running_loop()
    with _INFLIGHT_LOCK:
        _INFLIGHT["n"] += 1
    try:
        future = loop.run_in_executor(None, contextvars.copy_context().run, _guarded_read, client,
                                      {"now": now, "slots": slots})
    except BaseException:
        with _INFLIGHT_LOCK:
            _INFLIGHT["n"] = max(0, _INFLIGHT["n"] - 1)
        raise
    try:
        status, payload = await asyncio.wait_for(asyncio.shield(future), timeout=bound)
    except asyncio.TimeoutError:
        for slot in slots:
            reasons[slot["i"]] = "timeout"
        logger.warning("[SV0] read failed: %s", "TimeoutError")
        return
    if status != "ok" or not isinstance(payload, dict):
        for slot in slots:
            reasons[slot["i"]] = "read_failed"
        logger.warning("[SV0] read failed: %s", payload if isinstance(payload, str) else "ValueError")
        return
    for slot in slots:
        got = payload.get(slot["i"])
        _settle(slot["i"], got, reasons, served, slot.get("said"))
        given = slot.get("tried") or slot.get("asked")
        if given and given[4]:  # CK2b-P2-6: the store key reads
            _say_hidden(dh, slot, slot.get("tried"), slot.get("asked"), reasons[slot["i"]])
        if slot.get("again"):  # SV0-APOSTROPHE
            _say_again(slot)
        _log_lowest(dh, slot, slot.get("tried") or slot.get("counted"))
