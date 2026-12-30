"""D09 FEED-WALKER: the catalogue feeds of the registry's fragrance feed hosts.

ENABLE_FEED_WALKER (read per call, the FIRST statement of ``main``):
unset / false / garbage -> OFF (one INFO line, exit 0, nothing read);
true / 1 / yes / on -> DRY RUN (fetches under the named agent, counts per host,
writes nothing); apply -> kb_products / kb_variants (insert-ignore) and
kb_offers (one observation per feed page; a re-observation updates the
KB_OFFER_UPSERT_SET columns only).

Readers: Shopify ``/products.json`` and the WooCommerce Store API; every other
feed mechanism is reported ``no_reader`` (D09b). Every URL is built on the
persisted robots record's origin and passes the per-URL gate (ToS required)
before and on every hop. Shopify feeds are currency-blind: the row's registry
currency labels them with the rung ``expected_missing``, and a per-handle probe
of ``/products/<handle>.json`` that disagrees skips the host with no row.

ENABLE_FEED_WALKER_SHOPIFY_STRICT (read once at the top of each Shopify host
walk, never memoised; Woo hosts never read it): unset / false / garbage -> OFF,
the walk above, request for request; true / 1 / yes / on -> after the base
gates a Shopify host needs an ISO-2 row country (else ``country_unknown``, no
request), and ONE read of the shop's ``/meta.json`` before page 1 replaces the
per-handle probe: an answer naming no ISO currency or no ISO-2 country ends the
host ``meta_unreadable``, a currency other than the row's ``currency_disagrees``,
a refused or failed read the walker's own reason, with nothing built; a country
other than the row's never ends the host: it is counted ``country_disagrees``
and named in the per-host line, and the offers keep the row's market. Each
variant's size comes from its own
text (the product title only for a one-variant product), and every variant
whose size another variant of the same product shares is refused
(``size_collision`` once per product, ``size_collision_variants`` per variant).
Every request to the host waits at least FEED_WALKER_SHOPIFY_DELAY_SECONDS
(default 10, clamped 2..60; a larger stored crawl delay wins), and one INFO line
per Shopify host carries the meta outcome and the two counts.

ENABLE_FEED_WALKER_WOO_BRAND_ATTR (read once at the top of each Woo host walk,
never memoised; Shopify and other hosts never read it): unset / false /
garbage -> OFF, the walk above, request for request; true / 1 / yes / on -> a
Woo product whose ``brands`` field names no brand may take it from ONE Store
API attribute that passes the live Woo service's name test (``taxonomy``
``pa_brand`` or ``name`` ``brand``) and carries exactly one term whose folded
text equals a house of the Latin house list (the lexicon's houses and the price
service's fragrance brand keywords; the whole value, never a substring) and
holds no format or control character, when the title names no other house:
neither a house of that list as folded words, nor, in a broad form (entities
unescaped, accents stripped, ``&`` read as ``and``, the word ``and`` dropped),
any house of the lexicon (its Arabic-script spellings included) or of the
keywords. The product is then kept under the term as the shop wrote it and
counted ``brand_from_attr``. Every other such
product waits with nothing stored: ``no_brand`` as with the switch off,
``brand_attr_wait`` and one reason (``brand_attr_missing``,
``brand_attr_ambiguous``, ``brand_attr_unresolved``, ``brand_attr_conflict``).
Categories, tags, the title, descriptions and other attributes are never a
brand source, the guards and the price checks run first, and one INFO line per
Woo host carries the six counts.

ENABLE_FEED_WALKER_SHOPIFY_READER_ONLY (read once per run in ``select_hosts``,
never memoised): unset / false / garbage -> OFF, the selection above, row for
row, and data/shopify_reader_only.json is never opened; true / 1 / yes / on ->
a live row whose host that file names and whose first fragrance registry entry
is a plain catalogue entry of the gcc tier (mechanism "", not is_shopify, not
render-only) is walked as a Shopify host, with the file's ISO-2 country in
place of the row's (the strict mode's country and every offer's market). The
stored row and the catalogue are never changed; the base gates (live, ToS,
currency, robots record) and the per-URL gate apply as to every host. One INFO
line per run gives the file's entry count and the hosts picked.

ENABLE_FEED_WALKER_SALLA_LIST (read once per run in ``select_hosts``, and only
while ENABLE_FEED_WALKER_SALLA is not OFF; never memoised): unset / false /
garbage -> OFF, the selection above, row for row, and
data/salla_reader_list.json is never opened; true / 1 / yes / on -> a live row
whose host that file names and whose first fragrance registry entry is a
catalogue entry with no mechanism or the mechanism salla_api (not is_shopify,
not render-only) is walked by the Salla reader with a copy of that entry whose
mechanism is salla_pages. A listed salla_api row keeps its entry for the live
price path; an unlisted one still ends ``no_reader``. The stored row and the
catalogue are never changed; the base gates (live, ToS, currency, robots
record) and the per-URL gate apply as to every host. One INFO line per run
gives the hosts loaded from that file, the entry count pinned in
SALLA_LIST_ENTRIES and the hosts picked.

ENABLE_FEED_WALKER_ZID_LIST (read once per run in ``select_hosts``, and only
while ENABLE_FEED_WALKER_ZID is not OFF; never memoised): unset / false /
garbage -> OFF, the selection above, row for row, and
data/zid_reader_list.json is never opened; true / 1 / yes / on -> a live row
whose host that file names and whose first fragrance registry entry is a
catalogue entry with no mechanism (not is_shopify, not render-only) is walked
by the Zid reader with a copy of that entry whose mechanism is zid. An
unlisted plain row is never walked by the Zid reader. The stored row and the
catalogue are never changed; the base gates (live, ToS, currency, robots
record) and the per-URL gate apply as to every host. One INFO line per run
gives the hosts loaded from that file, the entry count pinned in
ZID_LIST_ENTRIES and the hosts picked.

ENABLE_FEED_WALKER_BRAND_SPELLINGS (WB2; common.run_mode, read once at the top
of each Woo host walk whose ENABLE_FEED_WALKER_WOO_BRAND_ATTR is on, never
memoised; never read with that switch off or for any other host): OFF (unset,
blank, garbage, false, 0, no, off and the word dry) changes nothing. Dry (a
truthy value) changes no request, count, row or report entry and never opens
the file: a product whose attribute term waits brand_attr_unresolved because
its fold is no Latin house of the list (a term holding a format or control
character is never recorded) is recorded under that fold, and once per run,
right after the totals line, one INFO line per fold gives its count, a 0/1
conflict flag (the title names another house of the list), the suggested house
(as the list writes it, or -) and the fold cut to TERM_CUT characters: the most
frequent first, at most TERM_LINES_MAX lines, no other page text. Apply (the
word apply) uses BRAND_SPELLINGS_FILE, reviewed rows only, refused whole with
one WARNING per walk and a reason word when a row breaks a rule: a waiting term
whose fold is a spelling's is kept under that row's house
(brand_from_spelling), one whose fold is a new house's under the term as
written (brand_from_new_house), when the title names no other house of the list
or the file (else spelling_conflict, nothing stored); the file's houses also
join the attribute rule's conflict tests. One INFO line per Woo host walk gives
the three counts, one more the file's loaded and pinned entry counts.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import html
import ipaddress
import json
import logging
import os
import re
import sys
import unicodedata
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Dict, FrozenSet, List, Optional, Tuple
from urllib.parse import urlsplit

from scripts import feed_row_rules
from scripts import kb_seed_common as common

logger = logging.getLogger("cron_feed_walker")

FLAG = "ENABLE_FEED_WALKER"
PREFIX = "[FEED_WALKER]"
FEED_MECHANISMS = ("shopify", "woo_store_json", "magento_graphql", "salla_api", "algolia", "rest_json", "occ_rest")
READERS = ("shopify", "woo_store_json")
#: RDR seam: readers of further shop systems, ONE line per system:
#: registry mechanism -> (its switch, its module under scripts/). Each switch is
#: read with common.run_mode (unset / garbage OFF, true / 1 / yes / on DRY, apply
#: APPLY), per call; a system is selected and walked only while it is not OFF.
EXTRA_READERS: Dict[str, Tuple[str, str]] = {}
EXTRA_READERS["salla_pages"] = ("ENABLE_FEED_WALKER_SALLA", "feed_reader_salla")  # RDR-SALLA
EXTRA_READERS["zid"] = ("ENABLE_FEED_WALKER_ZID", "feed_reader_zid")  # RDR-ZID
SHOPIFY_PAGE = 250
WOO_PAGE = 100
SAMPLE_PER_HOST = 5
RANK_TOP = 500
FEED_TIMEOUT = 20.0
ML_MIN, ML_MAX = 1, 5000
SKU_MAX = 128
STRICT_FLAG = "ENABLE_FEED_WALKER_SHOPIFY_STRICT"
SHOPIFY_DELAY_KNOB = "FEED_WALKER_SHOPIFY_DELAY_SECONDS"
_ISO2 = re.compile(r"[A-Z]{2}")
WOO_BRAND_ATTR_FLAG = "ENABLE_FEED_WALKER_WOO_BRAND_ATTR"
READER_ONLY_FLAG = "ENABLE_FEED_WALKER_SHOPIFY_READER_ONLY"
#: SHOPS-2: the reader-only Shopify entries (host -> ISO-2 country), relative to the repository root.
READER_ONLY_FILE = "data/shopify_reader_only.json"
#: RDR-PIN: the entry count of READER_ONLY_FILE as committed (the keys of its "hosts" object). A unit that
#: adds or drops an entry changes this number in the same commit, so the reader job's build trigger, which
#: watches this file and not the list, rebuilds the job. Only logged beside the loaded count, never acted on.
READER_ONLY_ENTRIES = 41
#: SHOPS-6: the Salla reader list's switch, and the list (one host per entry), relative to the repository root.
SALLA_LIST_FLAG = "ENABLE_FEED_WALKER_SALLA_LIST"
SALLA_LIST_FILE = "data/salla_reader_list.json"
#: SHOPS-6: the entry count of SALLA_LIST_FILE as committed (the items of its "hosts" list). A unit that
#: adds or drops an entry changes this number in the same commit, so the reader job's build trigger, which
#: watches this file and not the list, rebuilds the job. Only logged beside the loaded count, never acted on.
SALLA_LIST_ENTRIES = 14
#: SHOPS-8: the Zid reader list's switch, and the list (one host per entry), relative to the repository root.
ZID_LIST_FLAG = "ENABLE_FEED_WALKER_ZID_LIST"
ZID_LIST_FILE = "data/zid_reader_list.json"
#: SHOPS-8: the entry count of ZID_LIST_FILE as committed (the items of its "hosts" list). A unit that
#: adds or drops an entry changes this number in the same commit, so the reader job's build trigger, which
#: watches this file and not the list, rebuilds the job. Only logged beside the loaded count, never acted on.
ZID_LIST_ENTRIES = 3
#: WB2: the reviewed brand spellings' switch (common.run_mode: a truthy value is dry and writes the term lines, the
#: word apply uses the file), read once per Woo host walk whose WOO_BRAND_ATTR_FLAG is on.
BRAND_SPELLINGS_FLAG = "ENABLE_FEED_WALKER_BRAND_SPELLINGS"
#: WB2: the reviewed spellings and new houses (rows enter by a data-only change under its own gate), relative to
#: the repository root; read only in the apply mode.
BRAND_SPELLINGS_FILE = "data/feed_walker_brand_spellings.json"
#: WB2: the entry count of BRAND_SPELLINGS_FILE as committed (the items of its "spellings" and "houses" lists). A
#: unit that adds or drops an entry changes this number in the same commit, so the reader job's build trigger,
#: which watches this file and not the spellings file, rebuilds the job. Only logged beside the loaded count, never
#: acted on.
BRAND_SPELLINGS_ENTRIES = 101
#: WB2, dry mode: at most TERM_LINES_MAX term lines a run, each fold cut to its first TERM_CUT characters.
TERM_LINES_MAX = 200
TERM_CUT = 40
#: WB2: a text of the spellings file holds 1..SPELLING_TEXT_MAX characters (the stored brand's bound); a row's
#: review date is YYYY-MM-DD.
SPELLING_TEXT_MAX = 128
_REVIEWED = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
#: CK2a: the cleaner's switch (common.run_mode; in this walker it only counts).
PARSER_V2_FLAG = "ENABLE_KB_PARSER_V2"
#: CK2a: every count key of one host, in the order of its log line (E7).
CLEAN_LOG_KEYS = tuple("clean_%s_%s" % (side, kind) for side in ("title", "brand") for kind in (
    "changed", "entity", "entity_unknown", "entity_invalid", "line_break", "control", "format",
    "space", "nfc", "entity_left", "emptied", "over_bound")) + ("clean_error",)
#: RDR-WHY: the fourteen drop counts the host line carries after no_brand, in line order (fixed words,
#: integers only): why a product read was not kept (no_jsonld to refused_product; with no_brand, with copy while
#: the copy mark is at apply, and with the second_page count of RDR-SMALL while that rule is at apply, they add up
#: to products minus kept), why a kept product has no offer (no_variant to refused_row, per variant or offer
#: attempt), and page_cap (1 when the Shopify or Woo page loop stopped at FEED_WALKER_MAX_PAGES after a full
#: page). Log only: no count key, no row and no request comes of them. An option that the option rule leaves out
#: counts in the line row_rules alone.
DROP_LOG_KEYS = ("no_jsonld", "multi_offer", "non_fragrance", "counterfeit", "accessory", "variable_spread",
                 "no_identity", "refused_product", "no_variant", "no_price", "price_disagrees", "off_host",
                 "refused_row", "page_cap")
#: OPTION-WORD, only while the option rule counts: how many odd option texts of one host and of one run are logged.
OPTION_TEXTS_HOST, OPTION_TEXTS_RUN = 10, 300
#: RDR-THROTTLE: the throttle stop's switch (common.run_mode: unset / blank / garbage / "dry" OFF, nothing below
#: runs; a truthy word DRY logs the throttle line and the stop's decisions and walks every host as before; apply
#: skips), read once per run at the top of _run.
THROTTLE_STOP_FLAG = "ENABLE_FEED_WALKER_THROTTLE_STOP"
#: RDR-THROTTLE: Shopify hosts in a row that asked and ended throttled at pages=0 trip the stop (hosts of other
#: readers and Shopify hosts that asked nothing neither count nor break the row; any other answer resets it).
#: RDR-RETRY adds one case, a host that got a second ask: see ThrottleStop.
THROTTLE_STOP_AFTER = 3
#: RDR-THROTTLE: after a trip the Shopify hosts about to make their first request are numbered 1, 2, 3, ...; a
#: number that is a multiple of this one is a sample, walked as without the stop; every other numbered host is
#: skipped. A sample that ends any way but throttled at pages=0 lifts the stop for the hosts after it (RDR-RETRY:
#: for one that got a second ask see ThrottleStop).
THROTTLE_STOP_SAMPLE_EVERY = 5
#: RDR-THROTTLE: the reason word of a Shopify host the stop skipped.
THROTTLE_STOP_REASON = "throttle_stop"
#: RDR-THROTTLE: a Retry-After of 0..RETRY_AFTER_MAX seconds is logged as its integer, else as a fixed word.
RETRY_AFTER_MAX = 86400
_RETRY_DIGITS = re.compile(r"[0-9]+")
#: RDR-FIRST: the hosts that are asked before all others, in the order given, with commas between them. Unset or
#: blank: the order is as before. It moves shops that the run asks anyway and opens none; a host that is not in the
#: run's list is counted (named, not matched) and nothing else.
FIRST_HOSTS = "FEED_WALKER_FIRST_HOSTS"
#: RDR-KEEP: the kept cut's switch (common.run_mode: unset / blank / garbage / "dry" OFF, a shop whose reading does not
#: end ok writes nothing; a truthy word DRY logs what each cut reading holds and whether it would be written; apply also
#: writes it), read once per run at the top of _run. What a cut is: _cut_short; when it is written: _keep_cut.
KEEP_CUT_FLAG = "ENABLE_FEED_WALKER_KEEP_CUT"
#: RDR-KEEP: a stored price that runs out within this time counts as gone: a shop's turn moves by minutes from night to
#: night, so it would be gone before the next one.
KEEP_SOON = timedelta(hours=1)
#: RDR-KEEP: for how many days the app can show a stored price. Unset / blank / garbage: the stored price step's own
#: seven, and never fewer. When the app comes to show older prices this number has to go up first, or a cut reading
#: would be written over a list that still counts.
KEEP_DAYS = "FEED_WALKER_KEEP_DAYS"
#: RDR-KEEP: words of a 429 or 5xx that asks the visitor for a proof, and of one that says no in plain words. Wider than
#: the challenge test: a false hit only leaves the night as it was. A page that merely loads the platform's own script,
#: or carries a rule for robots, asks for none.
_ASKS_PROOF = re.compile(r"captcha|turnstile|robot(?!s)|human|verify (?:that )?you|verifying|(?:to be|being) verified"
                         r"|checking your browser|challenge(?!-platform)", re.I)
_SAYS_NO = re.compile(r"blocked|denied|forbidden|automated", re.I)

#: RDR-RETRY: the one second ask's switch (common.run_mode: unset / blank / garbage / "dry" OFF, nothing below runs;
#: a truthy word DRY logs and counts the waits it would have made and makes none; apply waits and asks again), read
#: once per run at the top of _run.
RETRY_ONCE_FLAG = "ENABLE_FEED_WALKER_RETRY_AFTER"
#: RDR-RETRY: a 429 whose Retry-After names 1..RETRY_WAIT_MAX seconds is waited for; any other one is as before.
RETRY_WAIT_MAX = 120
#: RDR-RETRY: the named waits of one run add up to at most this many seconds; a wait that would pass it is not made.
RETRY_RUN_MAX = 900
#: RDR-RETRY: a page's tag anywhere in a 429's body makes it a page (it may be a check, not a waiting time).
_PAGE_TAG = re.compile(r"<(?:!doctype|html|head|title|body|script)\b", re.IGNORECASE)
#: RDR-REFUSAL-NOTE: the headers whose values the line of a refusal holds: those that speak of a limit, those that say
#: who answered and when, and the edge's and the platform's own. Of every other header the line holds the name only: a
#: cookie or a key never joins this list.
REFUSAL_HEADERS = ("retry-after", "ratelimit", "ratelimit-policy", "x-ratelimit-limit", "x-ratelimit-remaining",
                   "x-ratelimit-reset", "x-envoy-ratelimited", "server", "via", "powered-by", "content-type", "date",
                   "age", "cf-ray", "cf-mitigated", "cf-cache-status", "x-request-id", "x-dc", "x-shopid",
                   "x-shardid", "x-sorting-hat-podid", "x-sorting-hat-shopid")
#: RDR-REFUSAL-NOTE: how many signs of a value, of the body and of a header's name the line holds, and how many names.
REFUSAL_VALUE_CUT, REFUSAL_BODY_CUT, REFUSAL_NAME_CUT, REFUSAL_NAMES = 80, 300, 40, 60
#: RDR-REFUSAL-NOTE: an internet address in a refusal's text, which may be ours, the one that asked: four numbers or
#: more with dots between them, or hexadecimal groups with colons that are no clock time. And a limit's partition key
#: (pk=), which may be that address in another form. Wider than the addresses there are: a text too many only costs that
#: text. An address written in another way (its signs coded, with dashes, as one number) is not known.
_NET_ADDRESS = re.compile(r"(?<![0-9])[0-9]{1,3}(?:\.[0-9]{1,3}){3,}(?![0-9])"
                          r"|(?<![0-9A-Fa-f:])(?![0-9]{1,2}:[0-9]{2}:[0-9]{2}(?![0-9A-Fa-f:]))(?=[A-Fa-f:]*[0-9])"
                          r"[0-9A-Fa-f]*(?::[0-9A-Fa-f]*){2,}(?:\.[0-9]{1,3})*"
                          r"|(?<=[; ]pk=)[^;, ]+")
#: RDR-REFUSAL-NOTE: a sign that no header's name may hold; the line writes ? for it (a tag in a name: ?ip?xxxx?).
_NO_NAME_SIGN = re.compile(r"[^0-9a-z!#$%&'*+.^_`|~-]")
#: the Arabic-script blocks: Arabic, Arabic Supplement, Arabic Extended-A and the two presentation-form blocks
_ARABIC_BLOCKS = ((0x0600, 0x06FF), (0x0750, 0x077F), (0x08A0, 0x08FF), (0xFB50, 0xFDFF), (0xFE70, 0xFEFF))
_FOLD_RUN = re.compile(r"[\W_]+")
#: CAT-1: the category counts' switch (the house boolean), read once per run at the top of _run. Log only: the counts
#: live in HostWalk.cat and HostWalk.cat_kinds, never in a host's counts, the totals or the report.
CATEGORY_COUNT_FLAG = "ENABLE_FEED_WALKER_CATEGORY_COUNT"
#: RDR-SMALL: the switch of the line on how a host's list ended (the house boolean), read once per run at the top
#: of _run. Log only: one line after the host's own, made of the answer in hand, never of an address or a text.
LIST_END_FLAG = "ENABLE_FEED_WALKER_LIST_END"
#: CAT-1: the category_gate groups counted on their own, in precedence order (any other group counts as other).
CAT_GROUPS = ("makeup", "haircare", "skincare")
#: CAT-1: the sixteen integers of the cat and cat_total lines, in line order.
CAT_LOG_KEYS = ("dropped", "makeup", "makeup_multi", "makeup_gtin", "haircare", "haircare_multi", "haircare_gtin",
                "skincare", "skincare_multi", "skincare_gtin", "other", "none", "acc_makeup", "acc_haircare",
                "acc_skincare", "error")
#: CAT-1: at most CAT_KIND_LINES_MAX cat_kind lines a run.
CAT_KIND_LINES_MAX = 100
#: RDR-PERF: the perfume test's switch (common.run_mode), read once per run at the top of _run. Off (unset, blank,
#: garbage, false, 0, no, off and the word dry): nothing of the unit runs, its list is never opened and no line of it
#: is logged. Only for a product whose fragrance signal is missing, two added rules are asked: words (the category
#: gate finds a concentration or form word in the title or the kinds and no word of another category in the title)
#: and shop (a host of the list, no word of another category, a size of PERF_SIZE_MIN..PERF_SIZE_MAX ml); an
#: exclusion word stops both. A truthy word (dry) only counts and samples: every product is kept or dropped as
#: before. The word apply lets a product a rule accepts go on to the counterfeit and accessory guards, and the four
#: mappers' size calls also read a size written with the Arabic unit where the Latin reading finds none. Log only:
#: the counts live in HostWalk.perf, never in a host's counts, the totals or the report.
PERFUME_TEST_FLAG = "ENABLE_FEED_WALKER_PERFUME_TEST"
#: RDR-PERF: the perfume shop list (hosts, rules_off, exclude_words), relative to the repository root.
PERFUME_SHOPS_FILE = "data/perfume_shops.json"
#: RDR-PERF: the entry counts of PERFUME_SHOPS_FILE as committed (the items of its "hosts", "rules_off" and
#: "exclude_words" lists). A unit that adds or drops an entry changes the number in the same commit. Only logged
#: beside the loaded counts, never acted on.
PERFUME_SHOPS_HOSTS = 50
PERFUME_SHOPS_RULES_OFF = 2
PERFUME_SHOPS_EXCLUDE_WORDS = 176
#: RDR-PERF: the seven integers of the perf and perf_total lines, in line order.
PERF_LOG_KEYS = ("words", "shop", "no_size", "excluded", "other_category", "ar_size", "error")
#: RDR-PERF: rule shop needs a size of PERF_SIZE_MIN..PERF_SIZE_MAX ml (both ends in).
PERF_SIZE_MIN, PERF_SIZE_MAX = 5, 150
#: RDR-PERF, dry mode: at most this many perf_sample lines per rule and host (other_category never), each title
#: folded to one line and cut to its first PERF_TITLE_CUT characters.
PERF_SAMPLE_CAPS = {"shop": 6, "words": 6, "no_size": 2, "excluded": 2}
PERF_TITLE_CUT = 80
#: RDR-PERF: the Arabic unit: one to four digits (ASCII, Arabic-Indic or extended Arabic-Indic) that no digit, full
#: stop, comma (the Arabic one too) or Arabic decimal or thousands separator precedes, an optional hyphen between
#: optional spaces, then the unit in its long or short spelling as a whole word (no character of the Arabic block
#: follows, but its comma, semicolon, question mark or full stop).
_ARABIC_ML = re.compile(r"(?<![0-9\u0660-\u0669\u06f0-\u06f9.,\u060c\u066b\u066c])"
                        r"([0-9\u0660-\u0669\u06f0-\u06f9]{1,4})\s*-?\s*(?:\u0645\u0644\u064a|\u0645\u0644)"
                        r"(?![\u0600-\u060b\u060d-\u061a\u061c-\u061e\u0620-\u06d3\u06d5-\u06ff])")
#: RDR-PERF: the characters a sample title turns into a space (line and paragraph separators are found by category).
_PERF_BREAKS = frozenset("\r\n\t\x0b\x0c\x85")
#: RDR-PERF2: a title that ends in "(100% off)" is a free-gift line, not a product on sale
_PERF_FREE_LINE = re.compile(r"\(\s*100\s*%\s*off\s*\)\s*$", re.IGNORECASE)
#: RDR-PERF2: a multi-pack mark: "x 3 pc", "x3pcs", "3pcs", "4 pieces" (two or more)
_PERF_PACK = re.compile(
    r"(?:\bx\s*(?:[2-9]|[1-9]\d{1,2})\s*(?:pcs?|pieces?)\b|\b(?:[2-9]|[1-9]\d{1,2})\s*(?:pcs|pieces)\b)",
    re.IGNORECASE,
)
#: RDR-TEXT: the text read's switch (common.run_mode), read once per run at the top of _run. Off: nothing of the unit
#: runs, scripts/feed_text_read.py is not imported and no line of it is logged. On: that module counts, for every kept
#: product of the two feed readers, what its attribute list and its description say about strength and size; a truthy
#: word (dry) also logs samples, the word apply does not. In no mode does a request, row, count of a host, total or
#: report entry change.
TEXT_READ_FLAG = "ENABLE_FEED_WALKER_TEXT_READ"

#: RDR-TEXT, the shops' own words: "<seed>@<host>,<host>", read once per run at the top of _run. Unset or empty: nothing
#: of it runs, scripts/feed_shop_words.py is not imported and no line of it is logged. Set: for each host it names that
#: the WooCommerce reader walks, the log shows what the feed said about the products of a drawn sample (a hand check of
#: stored matches). In no case does a request, row, count of a host, total or report entry change.
SHOP_WORDS_SETTING = "FEED_WALKER_SHOP_WORDS"
#: RDR-NEG: the scent denial's switch (common.run_mode), read once per run at the top of _run. Off (unset, blank,
#: garbage, false, 0, no, off and the word dry): no rule is built, no function of the unit is called and no line of
#: it is logged. Asked of a product that passed the keep test (or RDR-PERF's apply keep) and the counterfeit and
#: accessory guards: does its TITLE hold a phrase of NEG_FAMILIES that denies a scent (whole-token runs on
#: category_gate.normalize's tokens), with no hold of _neg_verdict? A truthy word (dry) only counts: every product is
#: kept or dropped as before and one neg_total line per run follows the totals line. The word apply drops a TURNED
#: product the way of a product without a fragrance signal: it counts as non_fragrance on its host's line and in
#: the report, like any such drop. The unit's own counts live in HostWalk.neg and reach the one line only.
SCENT_DENIAL_FLAG = "ENABLE_FEED_WALKER_SCENT_DENIAL"
#: RDR-NEG: the version of the phrase list; a changed form, bounded mark or family changes it.
NEG_RULES_VERSION = 1
#: RDR-NEG: the eight families of version 1 in count order, each form with its BOUNDED mark (True): a run of a
#: bounded form counts only when every token after it is a size or number token; the other forms count anywhere.
NEG_FAMILIES: Tuple[Tuple[str, Tuple[Tuple[str, bool], ...]], ...] = (
    ("fragrance_free", (("fragrance free", True), ("free of fragrance", False), ("free from fragrance", False))),
    ("no_fragrance", (("no fragrance", False), ("no added fragrance", False), ("without fragrance", False))),
    ("unscented", (("unscented", False), ("non scented", False), ("scent free", True))),
    ("perfume_free", (("perfume free", True), ("parfum free", True), ("without perfume", False))),
    ("sans_parfum", (("sans parfum", False), ("sans parfums", False))),
    ("ar_without", (("\u0628\u062f\u0648\u0646 \u0639\u0637\u0631", True),
                    ("\u0628\u062f\u0648\u0646 \u0639\u0637\u0648\u0631", True),
                    ("\u0628\u062f\u0648\u0646 \u0631\u0627\u0626\u062d\u0629", True))),
    ("ar_free_of", (("\u062e\u0627\u0644\u064a \u0645\u0646 \u0627\u0644\u0639\u0637\u0631", True),
                    ("\u062e\u0627\u0644\u064a \u0645\u0646 \u0627\u0644\u0639\u0637\u0648\u0631", True),
                    ("\u062e\u0627\u0644 \u0645\u0646 \u0627\u0644\u0639\u0637\u0631", True),
                    ("\u062e\u0627\u0644 \u0645\u0646 \u0627\u0644\u0639\u0637\u0648\u0631", True),
                    ("\u062e\u0627\u0644\u064a\u0629 \u0645\u0646 \u0627\u0644\u0639\u0637\u0631", True),
                    ("\u062e\u0627\u0644\u064a\u0629 \u0645\u0646 \u0627\u0644\u0639\u0637\u0648\u0631", True))),
    ("ar_unscented", (("\u063a\u064a\u0631 \u0645\u0639\u0637\u0631", True),
                      ("\u063a\u064a\u0631 \u0645\u0639\u0637\u0631\u0629", True))),
)
#: RDR-NEG: the unit tokens that may follow a bounded run (besides any token that holds a digit).
NEG_UNIT_TOKENS = ("ml", "g", "gm", "gr", "oz", "\u0645\u0644", "\u062c\u0645", "\u063a", "\u063a\u0631\u0627\u0645")
#: RDR-NEG: a set word in the title holds a met product as set (normalised tokens).
NEG_SET_WORDS = ("set", "sets", "kit", "coffret", "bundle", "duo", "trio", "gift", "box", "pack", "hamper",
                 "collection", "\u0637\u0642\u0645", "\u0645\u062c\u0645\u0648\u0639\u0647",
                 "\u0647\u062f\u064a\u0647", "\u0628\u0643\u062c", "\u0628\u0627\u0642\u0647",
                 "\u0639\u0644\u0628\u0647")
#: RDR-NEG: the concentration labels of price_service.extract_concentration that hold a met product as strong (bare
#: Parfum is not one: it is the denial's own word in "parfum free" and "sans parfum").
NEG_STRONG = ("Extrait", "Parfum Intense", "EDP", "EDT", "EDC", "Eau Fraiche")
#: RDR-NEG: the tokens that hold a met product as strong (the lexicon's elixir, the Arabic parfum and toilette).
NEG_STRONG_TOKENS = ("elixir", "\u0628\u0627\u0631\u0641\u0627\u0646", "\u062a\u0648\u0627\u0644\u064a\u062a")
#: RDR-NEG: the perfume words, a copy of price_service.FRAGRANCE_PRODUCT_KEYWORDS and the category lexicon's
#: fragrance forms (the rows pin it to both): one of them in the title outside the met run holds it as mixed.
NEG_PERFUME_WORDS = ("perfume", "perfumes", "cologne", "fragrance", "fragrances", "eau de parfum", "eau de toilette",
                     "eau de cologne", "edp", "edt", "edc", "parfum", "extrait", "body spray", "body mist", "attar",
                     "oud", "colognes", "scent", "scents", "hair mist", "perfume oil", "oud oil", "hair perfume",
                     "body splash", "\u0639\u0637\u0631", "\u0639\u0637\u0648\u0631",
                     "\u0643\u0648\u0644\u0648\u0646\u064a\u0627",
                     "\u062f\u0647\u0646 \u0627\u0644\u0639\u0648\u062f",
                     "\u0628\u062e\u0627\u062e \u062c\u0633\u0645", "\u0645\u0639\u0637\u0631 \u0634\u0639\u0631")
#: RDR-NEG: the nouns of the four forms that end in "free": such a run counts only when the title writes every
#: "<noun> free" of it as ONE phrase (one space, hyphen-minus, U+2010 or zero-width space between the two words).
NEG_TIGHT_NOUNS = ("fragrance", "scent", "perfume", "parfum")
#: RDR-NEG: the groups of the category lexicon's non_fragrance section whose word in the title lets a bounded
#: run turn (group names of the lexicon's section; no term is copied). Version 1 reads the skincare group
#: only: the haircare group holds the bare word hair, which would turn a hair fragrance.
NEG_OTHER_GROUPS = ("skincare",)
#: RDR-NEG: the held words, in line order: followed (a bounded run followed by a word, or a "<noun> free" not written
#: as one phrase), followed_size and at_end (a bounded run followed only by sizes, or ending the title, without
#: a word of the skincare group of the category lexicon's non_fragrance section in the title),
#: strong, set, mixed, tag_only (a form only after the title).
NEG_HELD = ("followed", "followed_size", "at_end", "strong", "set", "mixed", "tag_only")
#: RDR-NEG: the integers of the neg_total line after hosts and turned, in line order.
NEG_LOG_KEYS = tuple(name for name, _forms in NEG_FAMILIES) + NEG_HELD + ("error",)

#: CK2b-P2-5: the filing rule's two switches (common.run_mode each: unset / blank / garbage / "dry" OFF, nothing below
#: runs; a truthy word counts and files as before; apply files by the rule), read once per run in _key_rule: setting a
#: listing apart from a product that its title contradicts, and joining it to the product with an equal store key.
KEY_SPLIT_FLAG = "ENABLE_KB_KEY_SPLIT"
KEY_JOIN_FLAG = "ENABLE_KB_KEY_JOIN"
#: CK2b-P2-5: the hosts whose titles end with their house, and what is read of the stored products.
TITLE_HOUSES_FILE = "data/feed_walker_title_houses.json"
KEY_RULE_COLUMNS = "id,brand,name,kb_variants(kb_offers(merchant_id))"
#: CK2b-P2-5: the most moves that one run writes to its log, in two rooms: KEY_MOVE_ROOM for the words of
#: KEY_MOVE_ROOM_WORDS (the old id of such a move stands in its line alone), KEY_MOVE_LINES for all others. They go out
#: in blocks of KEY_MOVE_BLOCK, with a pause in front of every block of every shop (the job's host drops what is above
#: 500 lines a second).
KEY_MOVE_LINES = 4000
KEY_MOVE_ROOM = 4000
KEY_MOVE_ROOM_WORDS = ("own_house", "split_by_key", "join_by_key")
KEY_MOVE_BLOCK = 200
#: RDR-COPY: the copy mark's switch (common.run_mode), read once per run at the top of _run. Off (unset, blank,
#: garbage, false, 0, no, off and the word dry): no rule is built, the own-brand setting is not read, no product
#: field is read for the unit, no other function of it is called and no line of it is logged. A truthy word (dry) only
#: counts and samples: every product is kept or dropped as before. The word apply drops, before any id or row, a
#: product whose title, brand field, option text or address marks it as a copy of another brand's perfume and a
#: product of a host of the own-brand setting that stands under another brand: it counts as copy on its host's
#: line (a second format, at apply only), in the report and in the totals (a title that an earlier guard drops stays
#: counted there). One marked option drops the whole product. A mark that stands only in a kind is
#: noted (counted and sampled, never dropped). The words live in scripts/copy_marks.py, imported inside functions.
COPY_MARK_FLAG = "ENABLE_FEED_WALKER_COPY_MARK"
#: RDR-COPY: the operator's own-brand setting: JSON text of an object, host -> list of brand texts. A host of it is
#: read for its own-brand products only (an empty list: every product of it counts as listed). Read once per run
#: and only while the copy mark is not off; no line prints the setting's text; a host of it is named only as the
#: walked host it is, a brand of it only as a product's own stored brand in a dry sample; the list line holds its
#: host count only.
OWN_BRAND_HOSTS_SETTING = "FEED_WALKER_OWN_BRAND_HOSTS"
#: RDR-COPY: the integers of the copy and copy_total lines, in line order (copy = title + address + brand + option +
#: brand_type + listed; kind counts the noted products).
COPY_LOG_KEYS = ("copy", "title", "kind", "address", "brand", "option", "brand_type", "listed", "noted", "stopped",
                 "genuine", "error")
#: RDR-COPY, dry mode: at most this many copy_sample lines per host and outcome (held: stopped and genuine together),
#: each title and seen text folded to one line and cut as a perf sample's title.
COPY_SAMPLE_CAPS = {"copy": 12, "noted": 4, "held": 4}


def feed_walker_mode() -> str:
    return common.run_mode(FLAG)


def max_pages() -> int:
    return common.int_knob("FEED_WALKER_MAX_PAGES", 40, 1, 200)


def currency_probes() -> int:
    return common.int_knob("FEED_WALKER_CURRENCY_PROBES", 3, 0, 10)


def shopify_strict_enabled() -> bool:
    """ENABLE_FEED_WALKER_SHOPIFY_STRICT with the house idiom, read per call."""
    return common.house_flag(STRICT_FLAG)


def woo_brand_attr_enabled() -> bool:
    """ENABLE_FEED_WALKER_WOO_BRAND_ATTR with the house idiom, read per call."""
    return common.house_flag(WOO_BRAND_ATTR_FLAG)


def shopify_reader_only_enabled() -> bool:
    """ENABLE_FEED_WALKER_SHOPIFY_READER_ONLY with the house idiom, read per call."""
    return common.house_flag(READER_ONLY_FLAG)


def salla_list_enabled() -> bool:
    """ENABLE_FEED_WALKER_SALLA_LIST with the house idiom, read per call (SHOPS-6)."""
    return common.house_flag(SALLA_LIST_FLAG)


def zid_list_enabled() -> bool:
    """ENABLE_FEED_WALKER_ZID_LIST with the house idiom, read per call (SHOPS-8)."""
    return common.house_flag(ZID_LIST_FLAG)


def clean_mode() -> str:
    """ENABLE_KB_PARSER_V2 with common.run_mode, read per call (CK2a: counts only)."""
    return common.run_mode(PARSER_V2_FLAG)


def brand_spellings_mode() -> str:
    """ENABLE_FEED_WALKER_BRAND_SPELLINGS with common.run_mode, read per call (WB2: dry writes the term lines,
    apply uses the reviewed file; read only at the top of a Woo host walk whose WB switch is on)."""
    return common.run_mode(BRAND_SPELLINGS_FLAG)


def throttle_stop_mode() -> str:
    """ENABLE_FEED_WALKER_THROTTLE_STOP with common.run_mode, read once per run at the top of _run (RDR-THROTTLE: dry
    logs what the stop would do and walks every host, apply skips)."""
    return common.run_mode(THROTTLE_STOP_FLAG)


def retry_once_mode() -> str:
    """ENABLE_FEED_WALKER_RETRY_AFTER with common.run_mode, read once per run at the top of _run (RDR-RETRY: dry logs
    the waits it would make, apply makes them and asks once more)."""
    return common.run_mode(RETRY_ONCE_FLAG)


def keep_cut_mode() -> str:
    """ENABLE_FEED_WALKER_KEEP_CUT with common.run_mode, read once per run at the top of _run (RDR-KEEP: dry logs what
    a cut reading holds, apply also writes it where it brings more than it hides)."""
    return common.run_mode(KEEP_CUT_FLAG)


def category_count_enabled() -> bool:
    """ENABLE_FEED_WALKER_CATEGORY_COUNT with the house idiom, read once per run at the top of _run (CAT-1: log
    only)."""
    return common.house_flag(CATEGORY_COUNT_FLAG)


def list_end_enabled() -> bool:
    """ENABLE_FEED_WALKER_LIST_END with the house idiom, read once per run at the top of _run (RDR-SMALL: log only)."""
    return common.house_flag(LIST_END_FLAG)


#: RDR-PLAIN: an id for a perfume whose name today's id cannot hold (scripts/feed_plain_names.py), by common.run_mode:
#: true counts and samples, apply stores. Its counts live in HostWalk.plain, never in a host's counts, the totals or
#: the report.
PLAIN_NAMES_FLAG = "ENABLE_FEED_WALKER_PLAIN_NAMES"
PLAIN_LOG_KEYS = ("named", "no_house", "tail", "gender_lost", "nameless", "goods", "not_bottle", "two_genders",
                  "option", "refused", "error")
#: the titles of a kind that a host's dry lines show: all that a person reads before apply is set, a few of the rest
PLAIN_READ_KINDS = ("named", "no_house", "tail", "gender_lost")
PLAIN_READ_CAP = 100
PLAIN_SAMPLE_CAP = 5


def perfume_test_mode() -> str:
    """ENABLE_FEED_WALKER_PERFUME_TEST with common.run_mode, read once per run at the top of _run (RDR-PERF: dry
    counts and samples, apply lets the two added rules keep a product)."""
    return common.run_mode(PERFUME_TEST_FLAG)


def scent_denial_mode() -> str:
    """ENABLE_FEED_WALKER_SCENT_DENIAL with common.run_mode, read once per run at the top of _run (RDR-NEG: dry
    counts, apply drops a product whose title denies a scent)."""
    return common.run_mode(SCENT_DENIAL_FLAG)


def copy_mark_mode() -> str:
    """ENABLE_FEED_WALKER_COPY_MARK with common.run_mode, read once per run at the top of _run (RDR-COPY: dry
    counts and samples, apply drops a marked copy)."""
    return common.run_mode(COPY_MARK_FLAG)


def own_brand_hosts() -> Dict[str, Tuple[str, ...]]:
    """RDR-COPY: the own-brand setting, read with one lookup: {} when unset or blank; else a JSON object whose keys
    are hosts (stripped and lower-cased here) and whose values are lists of brand texts. Raises on bad JSON or any
    other shape; the caller logs the type's name only, never the value."""
    import os

    raw = os.getenv(OWN_BRAND_HOSTS_SETTING)
    if raw is None or not raw.strip():
        return {}
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise TypeError("own_brand_hosts")
    out: Dict[str, Tuple[str, ...]] = {}
    for host, brands in data.items():
        if not isinstance(host, str) or not isinstance(brands, list) or not all(isinstance(b, str) for b in brands):
            raise TypeError("own_brand_hosts")
        out[host.strip().lower()] = tuple(brands)
    return out


def text_read_mode() -> str:
    """ENABLE_FEED_WALKER_TEXT_READ with common.run_mode, read once per run at the top of _run (RDR-TEXT: counts only,
    dry with samples)."""
    return common.run_mode(TEXT_READ_FLAG)


def reader_only_hosts() -> Dict[str, str]:
    """SHOPS-2: host -> ISO-2 country from READER_ONLY_FILE. A missing, unreadable or
    malformed file gives {} (no host gains a reader); a value that is not two
    upper-case letters drops its host. Called only while the switch is on."""
    from pathlib import Path

    try:
        data = json.loads((Path(__file__).resolve().parent.parent / READER_ONLY_FILE).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - an unreadable file opens no host
        return {}
    hosts = data.get("hosts") if isinstance(data, dict) else None
    if not isinstance(hosts, dict):
        return {}
    return {h.strip().lower(): c for h, c in hosts.items()
            if isinstance(h, str) and isinstance(c, str) and _ISO2.fullmatch(c)}


def salla_list_hosts() -> FrozenSet[str]:
    """SHOPS-6: the hosts of SALLA_LIST_FILE, stripped and lower-cased. A missing,
    unreadable or malformed file, a value that is not an object, or "hosts" that is
    not a list gives an empty set (no host gains a reader); an element that is not a
    string, or is empty, drops itself. Called only while the switch is on."""
    from pathlib import Path

    try:
        data = json.loads((Path(__file__).resolve().parent.parent / SALLA_LIST_FILE).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - an unreadable file opens no host
        return frozenset()
    hosts = data.get("hosts") if isinstance(data, dict) else None
    if not isinstance(hosts, list):
        return frozenset()
    return frozenset(h.strip().lower() for h in hosts if isinstance(h, str) and h.strip())


def zid_list_hosts() -> FrozenSet[str]:
    """SHOPS-8: the hosts of ZID_LIST_FILE, stripped and lower-cased. A missing,
    unreadable or malformed file, a value that is not an object, or "hosts" that is
    not a list gives an empty set (no host gains a reader); an element that is not a
    string, or is empty, drops itself. Called only while the list switch is
    effective."""
    from pathlib import Path

    try:
        data = json.loads((Path(__file__).resolve().parent.parent / ZID_LIST_FILE).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - an unreadable file opens no host
        return frozenset()
    hosts = data.get("hosts") if isinstance(data, dict) else None
    if not isinstance(hosts, list):
        return frozenset()
    return frozenset(h.strip().lower() for h in hosts if isinstance(h, str) and h.strip())


@dataclass(frozen=True)
class PerfumeShops:
    """RDR-PERF: the loaded perfume shop list: the hosts and rules_off stripped and lower-cased, each exclusion
    entry as the tuple of category_gate.normalize's tokens."""

    hosts: FrozenSet[str]
    rules_off: FrozenSet[str]
    exclude: Tuple[Tuple[str, ...], ...]


def _perf_texts(data: Dict[str, Any], key: str) -> List[str]:
    """RDR-PERF: the list under ``key`` of the shop list when every item is a text that is not blank; else
    ValueError."""
    values = data.get(key)
    if not isinstance(values, list) or not all(isinstance(v, str) and v.strip() for v in values):
        raise ValueError(key)
    return values


def perfume_shops() -> PerfumeShops:
    """RDR-PERF: PERFUME_SHOPS_FILE as a PerfumeShops. A fault is never swallowed: a missing or unreadable file and
    broken JSON raise as they come; a wrong shape raises ValueError (the top level not an object; "hosts",
    "rules_off" or "exclude_words" not a list of texts that are not blank; an exclusion entry with no token), and
    so does an EMPTY category lexicon: both rules read another category's words from it, so without it rule shop
    would keep every sized product of a listed host. Called only while the switch is not off."""
    from pathlib import Path

    data = json.loads((Path(__file__).resolve().parent.parent / PERFUME_SHOPS_FILE).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("shape")
    hosts = _perf_texts(data, "hosts")
    rules_off = _perf_texts(data, "rules_off")
    words = _perf_texts(data, "exclude_words")
    from app.services import category_gate as cg

    if not cg.load_lexicon().terms:
        raise ValueError("lexicon")
    exclude = []
    for entry in words:
        tokens = tuple(cg.normalize(entry))
        if not tokens:
            raise ValueError("exclude_words")
        exclude.append(tokens)
    return PerfumeShops(hosts=frozenset(h.strip().lower() for h in hosts),
                        rules_off=frozenset(h.strip().lower() for h in rules_off), exclude=tuple(exclude))


@dataclass(frozen=True)
class NegRules:
    """RDR-NEG: the built phrase list: each family's forms as category_gate.normalize's token runs with their bounded
    marks, the unit, set and strong tokens, the perfume words' runs and, per noun of NEG_TIGHT_NOUNS, the two patterns
    of the tight join (any joiner, one joiner). It holds no term of the category lexicon: _neg_verdict reads that
    list through category_gate.scan at verdict time."""

    families: Tuple[Tuple[str, Tuple[Tuple[Tuple[str, ...], bool], ...]], ...]
    units: FrozenSet[str]
    sets: FrozenSet[str]
    strong_tokens: FrozenSet[str]
    perfume: Tuple[Tuple[str, ...], ...]
    tight: Tuple[Tuple[str, Any, Any], ...]


def _neg_rules() -> NegRules:
    """RDR-NEG: the constants as a NegRules, every text through category_gate.normalize. A form or perfume word of no
    token or of more than three, or a unit, set or strong word that is not one token, raises ValueError. Called by
    _run only while the switch is not off."""
    from app.services import category_gate as cg

    families = []
    for name, forms in NEG_FAMILIES:
        runs = []
        for text, bounded in forms:
            run = tuple(cg.normalize(text))
            if not 1 <= len(run) <= 3:
                raise ValueError("form")
            runs.append((run, bool(bounded)))
        families.append((name, tuple(runs)))
    words = {}
    for key, texts in (("units", NEG_UNIT_TOKENS), ("sets", NEG_SET_WORDS), ("strong_tokens", NEG_STRONG_TOKENS)):
        found = set()
        for text in texts:
            run = cg.normalize(text)
            if len(run) != 1:
                raise ValueError(key)
            found.add(run[0])
        words[key] = frozenset(found)
    perfume = []
    for text in NEG_PERFUME_WORDS:
        run = tuple(cg.normalize(text))
        if not 1 <= len(run) <= 3:
            raise ValueError("perfume")
        perfume.append(run)
    tight = tuple((noun, re.compile(r"(?<![^\W_])" + re.escape(noun) + r"[\W_]+free(?![^\W_])"),
                   re.compile(r"(?<![^\W_])" + re.escape(noun) + r"[ \-\u2010\u200b]free(?![^\W_])"))
                  for noun in NEG_TIGHT_NOUNS)
    return NegRules(families=tuple(families), units=words["units"], sets=words["sets"],
                    strong_tokens=words["strong_tokens"], perfume=tuple(perfume), tight=tight)


def _spelling_text(value: Any) -> Optional[str]:
    """WB2: a text of the spellings file, stripped, when it holds 1..SPELLING_TEXT_MAX characters, no format or
    control character and a fold that is not empty; else None."""
    if not isinstance(value, str) or any(unicodedata.category(ch) in ("Cf", "Cc") for ch in value):
        return None
    text = value.strip()
    if not text or len(text) > SPELLING_TEXT_MAX or not _fold(text):
        return None
    return text


def _row_reason(row: Any, houses: FrozenSet[str], spellings: Dict[str, str], new_houses: Dict[str, str],
                spelling: bool) -> Optional[str]:
    """WB2: None when one row of the spellings file is valid (it is then taken into ``spellings`` or
    ``new_houses``), else the reason word that refuses the whole file."""
    if not isinstance(row, dict):
        return "shape"
    house = _spelling_text(row.get("house"))
    term = _spelling_text(row.get("term")) if spelling else house
    if house is None or term is None:
        return "text"
    reviewed = row.get("reviewed")
    if not (isinstance(reviewed, str) and _REVIEWED.fullmatch(reviewed)):
        return "date"
    fold = _fold(term)
    if not spelling:
        if fold in houses:
            return "house"
        if fold in new_houses:
            return "repeat"
        new_houses[fold] = house
        return None
    if fold in houses:
        return "term"
    if fold in spellings or fold in new_houses:
        return "repeat"
    if _fold(house) not in houses and _fold(house) not in new_houses:
        return "house"
    spellings[fold] = house
    return None


def brand_spellings(houses: FrozenSet[str]) -> Tuple[Dict[str, str], Dict[str, str], Optional[str]]:
    """WB2, apply mode: (term fold -> the spelling row's house, new house fold -> the house as written, None)
    from BRAND_SPELLINGS_FILE, every text stripped; or ({}, {}, a reason word) when the file is refused whole,
    so nothing resolves from it: missing; unreadable; shape (not an object, "spellings" or "houses" not a list,
    a row not an object); version (not 1); text (empty, over SPELLING_TEXT_MAX characters, a format or control
    character, a fold that is empty); date (not YYYY-MM-DD); term (a term folds to a Latin house of
    ``houses``); repeat (a term or a new house repeats a fold, or a new house equals a term's fold); house (a
    spelling's house folds to neither a Latin house of ``houses`` nor a new house, or a new house folds to a
    Latin house of ``houses``). The new houses are read first; the first reason found refuses the file."""
    from pathlib import Path

    try:
        data = json.loads((Path(__file__).resolve().parent.parent / BRAND_SPELLINGS_FILE).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}, {}, "missing"
    except Exception:  # noqa: BLE001 - an unreadable file resolves nothing
        return {}, {}, "unreadable"
    if not isinstance(data, dict):
        return {}, {}, "shape"
    version = data.get("version")
    if type(version) is not int or version != 1:
        return {}, {}, "version"
    rows, house_rows = data.get("spellings"), data.get("houses")
    if not isinstance(rows, list) or not isinstance(house_rows, list):
        return {}, {}, "shape"
    spellings: Dict[str, str] = {}
    new_houses: Dict[str, str] = {}
    reason = None
    for row in house_rows:
        reason = reason or _row_reason(row, houses, spellings, new_houses, False)
    for row in rows:
        reason = reason or _row_reason(row, houses, spellings, new_houses, True)
    if reason is not None:
        return {}, {}, reason
    return spellings, new_houses, None


def _reader_only_view(row: Dict[str, Any], country: str) -> Optional[Tuple[Dict[str, Any], Dict[str, Any]]]:
    """SHOPS-2: (a copy of ``row`` whose country is ``country``, a copy of its entry
    whose mechanism is "shopify") when the row's first fragrance registry entry is
    a plain catalogue entry of the gcc tier (mechanism "", not is_shopify, not
    render-only); else None. Neither the row nor the entry is changed."""
    for e in common.registry_entries(row):
        if not _fragrance_entry(e):
            continue
        if (e.get("origin") == "catalog" and (e.get("mechanism") or "") == "" and e.get("tier") == "gcc"
                and e.get("is_shopify") is not True and e.get("is_render_only") is not True):
            return dict(row, country=country), dict(e, mechanism="shopify")
        return None
    return None


def _salla_list_view(row: Dict[str, Any]) -> Optional[Tuple[Dict[str, Any], Dict[str, Any]]]:
    """SHOPS-6: (``row`` itself, a copy of its entry whose mechanism is "salla_pages")
    when the row's first fragrance registry entry is a catalogue entry with no
    mechanism or the mechanism salla_api (not is_shopify, not render-only); else
    None. Neither the row nor the entry is changed."""
    for e in common.registry_entries(row):
        if not _fragrance_entry(e):
            continue
        if (e.get("origin") == "catalog" and (e.get("mechanism") or "") in ("", "salla_api")
                and e.get("is_shopify") is not True and e.get("is_render_only") is not True):
            return row, dict(e, mechanism="salla_pages")
        return None
    return None


def _zid_list_view(row: Dict[str, Any]) -> Optional[Tuple[Dict[str, Any], Dict[str, Any]]]:
    """SHOPS-8: (``row`` itself, a copy of its entry whose mechanism is "zid")
    when the row's first fragrance registry entry is a catalogue entry with no
    mechanism (not is_shopify, not render-only); else None. Neither the row nor
    the entry is changed."""
    for e in common.registry_entries(row):
        if not _fragrance_entry(e):
            continue
        if (e.get("origin") == "catalog" and (e.get("mechanism") or "") == ""
                and e.get("is_shopify") is not True and e.get("is_render_only") is not True):
            return row, dict(e, mechanism="zid")
        return None
    return None


def shopify_delay_seconds() -> float:
    """FEED_WALKER_SHOPIFY_DELAY_SECONDS: unset, garbage or <= 0 -> 10; else clamped 2..60."""
    return common.float_knob(SHOPIFY_DELAY_KNOB, 10.0, 2.0, 60.0)


def extra_mechanisms_on() -> FrozenSet[str]:
    """The EXTRA_READERS mechanisms whose switch is not OFF, read per call."""
    return frozenset(m for m, (flag, _) in EXTRA_READERS.items() if common.run_mode(flag) != common.MODE_OFF)


def _extra_reader(mech: Any) -> Optional[Tuple[Any, str]]:
    """(reader module, its mode) for an EXTRA_READERS mechanism whose switch is not
    OFF, read per call; the module is imported only then. Else None."""
    spec = EXTRA_READERS.get(mech) if isinstance(mech, str) else None
    if spec is None:
        return None
    mode = common.run_mode(spec[0])
    if mode == common.MODE_OFF:
        return None
    import importlib

    return importlib.import_module("scripts." + spec[1]), mode


def _fragrance_entry(entry: Dict[str, Any]) -> bool:
    cats = entry.get("categories")
    return not cats or (isinstance(cats, list) and "fragrances" in cats)


def _feed_entry(row: Dict[str, Any], extra: FrozenSet[str] = frozenset()) -> Optional[Dict[str, Any]]:
    for e in common.registry_entries(row):
        mech = e.get("mechanism")
        if (mech in FEED_MECHANISMS or (isinstance(mech, str) and mech in extra)) and _fragrance_entry(e):
            return e
    return None


def first_hosts() -> List[str]:
    """RDR-FIRST: the hosts of FIRST_HOSTS in their order, each once."""
    named = [name.strip().lower() for name in os.getenv(FIRST_HOSTS, "").split(",")]
    return list(dict.fromkeys(name for name in named if name))


def select_hosts(rows: List[Any]) -> List[Tuple[Dict[str, Any], Dict[str, Any]]]:
    """The live, undenied rows with a fragrance feed entry, in walk order (tier
    bahrain first, then priority_rank, then host; the hosts of FIRST_HOSTS before all)."""
    from app.services import deny_hosts as dh
    extra = extra_mechanisms_on()
    ro_on = shopify_reader_only_enabled()
    ro = reader_only_hosts() if ro_on else {}
    if ro_on:
        logger.info("%s reader_list loaded=%d pinned=%d", PREFIX, len(ro), READER_ONLY_ENTRIES)
    ro_picked = 0
    sl_on = "salla_pages" in extra and salla_list_enabled()
    sl = salla_list_hosts() if sl_on else frozenset()
    sl_picked = 0
    zl_on = "zid" in extra and zid_list_enabled()
    zl = zid_list_hosts() if zl_on else frozenset()
    zl_picked = 0

    picked = []
    for row in rows or []:
        if not isinstance(row, dict) or row.get("status") != "live" or row.get("deny"):
            continue
        host = row.get("host")
        if not isinstance(host, str) or dh.is_denied_host(host):
            continue
        entry = None
        if host in sl:
            view = _salla_list_view(row)
            if view is not None:
                row, entry = view
                sl_picked += 1
        if entry is None and host in zl:
            view = _zid_list_view(row)
            if view is not None:
                row, entry = view
                zl_picked += 1
        if entry is None:
            entry = _feed_entry(row, extra)
        if entry is None and host in ro:
            view = _reader_only_view(row, ro[host])
            if view is not None:
                row, entry = view
                ro_picked += 1
        if entry is None:
            continue
        rank = entry.get("priority_rank") if isinstance(entry.get("priority_rank"), int) else 100
        picked.append(((0 if entry.get("tier") == "bahrain" else 1, rank, host), row, entry))
    picked.sort(key=lambda t: t[0])
    first = first_hosts()
    if first:
        place = {host: at for at, host in enumerate(first)}
        picked.sort(key=lambda t: place.get(t[0][2], len(first)))  # stable: the others keep their order
        matched = sum(t[0][2] in place for t in picked)
        logger.info("%s first_hosts named=%d matched=%d", PREFIX, len(first), matched)
    if ro_on:
        logger.info("%s reader_only entries=%d picked=%d", PREFIX, len(ro), ro_picked)
    if sl_on:
        logger.info("%s salla_list loaded=%d pinned=%d picked=%d", PREFIX, len(sl), SALLA_LIST_ENTRIES, sl_picked)
    if zl_on:
        logger.info("%s zid_list loaded=%d pinned=%d picked=%d", PREFIX, len(zl), ZID_LIST_ENTRIES, zl_picked)
    return [(row, entry) for _, row, entry in picked]


def _json(body: str) -> Any:
    try:
        return json.loads(body)
    except Exception:  # noqa: BLE001 - an unreadable body is a bad feed
        return None


def _end_reason(res: Any) -> Optional[str]:
    """None for a usable 2xx, else the reason that ends the host's walk."""
    from app.services import robots_registry as rr

    if res.gate is not None:
        return res.gate
    if res.refused is not None:
        return "ssrf" if res.refused in ("initial", "hop") else str(res.refused)
    if res.status in (429, 503):
        return "throttled"
    if res.status is not None and rr._challenge(res.status, res.headers, res.body):
        return "challenge"
    if not common.ok_status(res.status):
        return "bad_feed"
    return None


def _cut_short(walk: HostWalk, res: Any, url: str) -> str:
    """RDR-KEEP: how this unusable answer to ``url`` cut a reading that had a page already: "wait" (429, 503), "error"
    (another 5xx) or "silent" (no answer at all: a time-out, a closed line). A 429 or 5xx that asks for a proof is
    "check" and one that says no is "denied": both keep nothing. "" for every other end, which keeps nothing and says
    nothing: a 4xx, a redirect that is answered, a word of a gate, of the address check or of our own name look-up."""
    from app.services import robots_registry as rr

    if walk.pages < 1 or res.refused is not None:
        return ""
    if res.status is None:
        return "silent"
    if res.url != url or not (res.status == 429 or 500 <= res.status < 600):
        return ""
    if rr._challenge(res.status, res.headers, res.body) or _ASKS_PROOF.search(res.body):
        return "check"
    if _SAYS_NO.search(res.body):
        return "denied"
    return "wait" if res.status in (429, 503) else "error"


def _ml(value: Any) -> Optional[int]:
    return value if isinstance(value, int) and ML_MIN <= value <= ML_MAX else None


def _conc(pid: str) -> Optional[str]:
    conc = pid.split("|")[3]
    return None if conc == "-" else conc


class HostWalk:
    def __init__(self, row: Dict[str, Any], entry: Dict[str, Any]) -> None:
        self.row = row
        self.entry = entry
        self.host = row["host"]
        self.reason = "ok"
        self.pages = 0
        self.products = 0
        self.kept = 0
        self.counts: Dict[str, int] = {}
        # RDR-WHY, for the host line only: the product rows the builder refused (refused_by_builder also counts
        # the variant and offer rows), and 1 when the page loop stopped at the cap after a full page.
        self.refused_products = 0
        self.page_cap = 0
        # RDR-THROTTLE, set by _run only while the throttle stop's switch is not off (else they stay as here and no
        # hook of the unit runs): throttle_on for the throttle line, which then holds the status of the answer that
        # ended the walk as throttled, its Retry-After word and where it came ("meta" or "feed"); the run's
        # ThrottleStop, and what it decided at this host's first request ("" when it was not asked, "ask",
        # "sample" or "skip").
        self.throttle_on = False
        self.throttle_status: Optional[int] = None
        self.throttle_retry = "none"
        self.throttle_at = ""
        self.throttle_stop: Any = None
        self.throttle_decision = ""
        # RDR-RETRY, set by _run for the throttle stop only: the shop was refused and got its one second ask.
        self.retry_refused = False
        # RDR-REFUSAL-NOTE, set by _run: the run's start time (taken when it has read the list of shops), and the
        # requests it had sent before this shop, in all and to the shops of its kind. None (no run): no line.
        self.run_before: Optional[Tuple[Any, int, int]] = None
        # RDR-KEEP, set by _run only while the kept cut's switch is not off (else it stays as here and no hook of the
        # unit runs): keep_on for the page loop, which then says in cut how the reading was cut, see _cut_short; asks
        # counts what _standing asks the store.
        self.keep_on = False
        self.cut = ""
        self.asks = 0
        # RDR-SMALL, set by _run only while the list end's switch is on: list_end_on for the page loop, which then
        # keeps in list_end what kind of answer ended the list, see _note_list_end.
        self.list_end_on = False
        self.list_end: Any = None
        self.product_rows: Dict[str, Dict[str, Any]] = {}
        self.variant_rows: Dict[str, Dict[str, Any]] = {}
        self.offer_rows: List[Dict[str, Any]] = []
        self.samples: List[Dict[str, Any]] = []
        self.pids: set = set()
        self.notes: List[str] = []
        self.strict = False
        self.meta = "skipped"
        self.woo_attr = False
        self.houses: Optional[FrozenSet[str]] = None
        self.broad_houses: FrozenSet[Tuple[str, ...]] = frozenset()
        self.clean_mode = common.MODE_OFF
        self.spell_mode = common.MODE_OFF
        self.spellings: Dict[str, str] = {}
        self.new_houses: Dict[str, str] = {}
        self.new_broad: FrozenSet[Tuple[str, ...]] = frozenset()
        self.spell_loaded: Optional[int] = None
        self.spell_refused: Optional[str] = None
        self.waiting: List[Tuple[str, str, str]] = []
        # CAT-1, set by _run only while the category counts' switch is on (else cat_on stays False and no hook of the
        # unit runs): the host's category counts (a field of CAT_LOG_KEYS -> int) and its kinds (fold -> drops).
        self.cat_on = False
        self.cat: Dict[str, int] = {}
        self.cat_kinds: Dict[str, int] = {}
        # RDR-PERF, set by _run only while the perfume test's switch is not off and its list loaded (else perf_mode
        # stays off and no hook of the unit runs): the mode, the loaded list, the host's counts (only the fields
        # bumped) and, in the dry mode, its samples as (rule, title) pairs in the order taken.
        self.perf_mode = common.MODE_OFF
        self.perf_shops: Optional[PerfumeShops] = None
        self.perf: Dict[str, int] = {}
        self.perf_samples: List[Tuple[str, str]] = []
        # RDR-NEG, set by _run only while the scent denial's switch is not off and its rules built (else neg_mode
        # stays off and no hook of the unit runs): the mode, the built rules and the host's counts (only the words
        # bumped: a family's name, a held word or error).
        self.neg_mode = common.MODE_OFF
        self.neg_rules: Optional[NegRules] = None
        self.neg: Dict[str, int] = {}
        # RDR-PLAIN, set by _run only while its switch is not off (else plain_mode stays off and no hook of the unit
        # runs but _leave_plain_out, which is the filing step's): the mode, the host's counts, the type name of its
        # first fault and, in the dry mode, its samples: the kind, the id or -, the house field and the title.
        self.plain_mode = common.MODE_OFF
        self.plain: Dict[str, int] = {}
        self.plain_fault = ""
        self.plain_samples: List[Tuple[str, str, str, str]] = []
        # RDR-SMALL: the four row rules, all off until _run gives the run's modes.
        self.rules = feed_row_rules.RowRules(feed_row_rules.ALL_OFF)
        # RDR-COPY: the copy mark's mode, rules and own brands (None: not a host of the own-brand setting), set by
        # _run only while the switch is not off; its own counts and dry samples (never in self.counts but copy at
        # apply).
        self.copy_mode = common.MODE_OFF
        self.copy_rules: Any = None
        self.copy_own: Optional[Tuple[str, ...]] = None
        self.copy: Dict[str, int] = {}
        self.copy_samples: List[Tuple[Any, ...]] = []
        # RDR-TEXT, set by _run only while the text read's switch is not off, its module loaded and the host is read by
        # one of READERS (else it stays None and no hook of the unit runs): the host's HostTexts, which holds its
        # counts and its samples.
        self.text: Any = None
        # RDR-TEXT, set by _run only for a host that the setting of the shops' own words names: its ShopWords.
        self.words: Any = None
        # CK2b-P2-5, set by _run only while a filing switch is not off and the stored products were read (else it
        # stays None and no hook of the unit runs): the filing rule (app/services/kb_key_join.py) of this run.
        self.key_rule: Any = None

    def bump(self, key: str) -> None:
        common.bump(self.counts, key)

    def note(self, text: str) -> None:
        if text not in self.notes:
            self.notes.append(text)

    def drop_rows(self) -> None:
        self.product_rows.clear()
        self.variant_rows.clear()
        self.offer_rows.clear()

    def sample(self, title: str, brand: Any) -> None:
        if len(self.samples) < SAMPLE_PER_HOST:
            self.samples.append({"title": title, "brand": brand})


def _guards(walk: HostWalk, title: str, surface: str, product: Any = None,
            kinds: Optional[List[Any]] = None) -> bool:
    """A fragrance signal on the surface, then no counterfeit, no accessory."""
    from app.services import price_service as ps
    from scripts import seed_spec_spine as ssp

    if not ssp._has_fragrance_signal(surface):
        if walk.perf_mode == common.MODE_OFF or not _perf_note(walk, title, surface, product, kinds):
            walk.bump("non_fragrance")
            if walk.cat_on:
                _cat_note(walk, "non_fragrance", title, surface, product, kinds)
            return False
    if ps.is_counterfeit_listing(title):
        walk.bump("counterfeit")
        return False
    if ps.is_accessory_for_category(title, "fragrances"):
        walk.bump("accessory")
        if walk.cat_on:
            _cat_note(walk, "accessory", title, surface, product, kinds)
        return False
    # RDR-NEG, switch not off: a product that passed every guard (either keep) and whose title denies a scent is
    # counted, and at apply dropped the way of a product without a fragrance signal.
    if walk.neg_mode != common.MODE_OFF and _neg_note(walk, title, surface, kinds):
        walk.bump("non_fragrance")
        if walk.cat_on:
            _cat_note(walk, "non_fragrance", title, surface, product, kinds)
        return False
    return True


def _perf_note(walk: HostWalk, title: str, surface: str, product: Any, kinds: Optional[List[Any]]) -> bool:
    """RDR-PERF, switch not off, a product whose fragrance signal is missing: the verdict of the two added rules
    into walk.perf (and ar_size for a shop size read by the Arabic unit alone), and in the dry mode a sample within
    PERF_SAMPLE_CAPS. Every count of the product is applied after all its values are computed. True only in the
    apply mode when rule words or rule shop accepts. Never raises: a fault counts error and gives False."""
    try:
        verdict, arabic = _perf_verdict(walk, title, surface, product, kinds)
        sample = None
        if (walk.perf_mode == common.MODE_DRY and verdict in PERF_SAMPLE_CAPS
                and sum(1 for rule, _ in walk.perf_samples if rule == verdict) < PERF_SAMPLE_CAPS[verdict]):
            sample = (verdict, _perf_title(title))
        if verdict is not None:
            common.bump(walk.perf, verdict)
            if verdict == "shop" and arabic:
                common.bump(walk.perf, "ar_size")
        if sample is not None:
            walk.perf_samples.append(sample)
        return walk.perf_mode == common.MODE_APPLY and verdict in ("words", "shop")
    except Exception:  # noqa: BLE001 - a fault in the unit never changes a walk
        common.bump(walk.perf, "error")
        return False


def _perf_excluded(tokens: List[str], exclude: Tuple[Tuple[str, ...], ...]) -> bool:
    """RDR-PERF: True when an exclusion entry stands as a contiguous run of ``tokens``."""
    for entry in exclude:
        size = len(entry)
        if size and any(tuple(tokens[i:i + size]) == entry for i in range(len(tokens) - size + 1)):
            return True
    return False


def _perf_verdict(walk: HostWalk, title: str, surface: str, product: Any,
                  kinds: Optional[List[Any]]) -> Tuple[Optional[str], bool]:
    """RDR-PERF: (verdict, arabic) of one product whose fragrance signal is missing, in this order: a host of
    rules_off gives None at once; a free-gift line or a multi-pack mark in the title, or an exclusion entry in the
    title or in one kind, gives excluded; then two scans
    (the title and the kinds, then the title alone): words (a type word, no word of another category in the
    title); shop (a host of the list, no word of another category, the size of _perf_rule_size; no_size without
    one); other_category (a rule's own test met and stopped by a word of another category); else None. The kinds
    of a call without them are the surface's text after the title, as the category count reads them."""
    from app.services import category_gate as cg

    shops = walk.perf_shops
    host = walk.host.strip().lower()
    if host in shops.rules_off:
        return None, False
    if kinds is None:
        kinds = [surface[len(title):].strip() if surface.startswith(title) else ""]
    texts = [kind for kind in kinds if isinstance(kind, str)]
    if _PERF_FREE_LINE.search(title) or _PERF_PACK.search(title):
        return "excluded", False
    for text in [title] + texts:
        if _perf_excluded(cg.normalize(text), shops.exclude):
            return "excluded", False
    both = cg.scan([title] + texts)
    alone = cg.scan([title])
    if both.fragrance_type and not alone.non_fragrance:
        return "words", False
    listed = host in shops.hosts
    if listed and not both.non_fragrance:
        ml, arabic = _perf_rule_size(title, product)
        return ("shop", arabic) if ml is not None else ("no_size", False)
    if (both.fragrance_type and alone.non_fragrance) or (listed and both.non_fragrance):
        return "other_category", False
    return None, False


def _perf_rule_size(title: str, product: Any) -> Tuple[Optional[int], bool]:
    """RDR-PERF, rule shop: (ml, arabic) of the first candidate text (the title, then each variant's title) whose
    size lies in PERF_SIZE_MIN..PERF_SIZE_MAX: today's reading (_size_ml without a walk), and only where it gives
    None the Arabic unit's (arabic). (None, False) when no candidate gives such a size."""
    texts = [title]
    variants = product.get("variants") if isinstance(product, dict) else None
    if isinstance(variants, list):
        texts.extend(v["title"] for v in variants if isinstance(v, dict) and isinstance(v.get("title"), str))
    for text in texts:
        ml = _size_ml(None, text)
        arabic = ml is None
        if arabic:
            ml = _arabic_ml(text)
        if ml is not None and PERF_SIZE_MIN <= ml <= PERF_SIZE_MAX:
            return ml, arabic
    return None, False


def _arabic_ml(text: Any) -> Optional[int]:
    """RDR-PERF: the smallest size of ``text`` written with the Arabic unit (_ARABIC_ML), else None (no match, an
    empty text or not a text). No range check here."""
    if not isinstance(text, str) or not text:
        return None
    values = [int(m.group(1)) for m in _ARABIC_ML.finditer(text)]
    return min(values) if values else None


def _size_ml(walk: Optional[HostWalk], text: Optional[str]) -> Optional[int]:
    """RDR-PERF: the four mappers' size reading. Today's reading; only in the apply mode, where it gives None, the
    Arabic unit's (a fault counts error and gives None)."""
    from app.services import price_service as ps

    ml = ps.extract_size_ml_any(text)
    if ml is not None or walk is None or walk.perf_mode != common.MODE_APPLY:
        return ml
    try:
        return _arabic_ml(text)
    except Exception:  # noqa: BLE001 - a fault in the unit never changes a walk
        common.bump(walk.perf, "error")
        return None


def _perf_title(title: Any) -> str:
    """RDR-PERF: a sample's title on one line: line breaks, tabs and line or paragraph separators a space; control
    and format characters dropped; one space per run of spaces; cut to PERF_TITLE_CUT characters (a space left at
    the end of the cut dropped); the empty result written -."""
    text = title if isinstance(title, str) else ""
    text = "".join(" " if ch in _PERF_BREAKS or unicodedata.category(ch) in ("Zl", "Zp") else ch for ch in text)
    text = "".join(ch for ch in text if unicodedata.category(ch) not in ("Cc", "Cf"))
    cut = " ".join(text.split())[:PERF_TITLE_CUT].rstrip(" ")
    return cut or "-"


def _log_perf(totals: Dict[str, int]) -> None:
    """RDR-PERF, switch not off, once per run after the totals line and the category count's last lines: the
    perf_total line (each field summed over the run's hosts)."""
    values = [totals.get(key, 0) for key in PERF_LOG_KEYS]
    logger.info("%s perf_total words=%d shop=%d no_size=%d excluded=%d other_category=%d ar_size=%d error=%d",
                PREFIX, *values)


def _neg_note(walk: HostWalk, title: str, surface: str, kinds: Optional[List[Any]]) -> bool:
    """RDR-NEG, switch not off, a product that passed every guard: its verdict into walk.neg. True only in the apply
    mode when the verdict is a family's name (TURNED). Never raises: a fault counts error and gives False."""
    try:
        verdict = _neg_verdict(walk.neg_rules, title, surface, kinds)
        if verdict is not None:
            common.bump(walk.neg, verdict)
        return walk.neg_mode == common.MODE_APPLY and verdict in [name for name, _forms in NEG_FAMILIES]
    except Exception:  # noqa: BLE001 - a fault in the unit never changes a walk
        common.bump(walk.neg, "error")
        return False


def _neg_starts(tokens: List[str], run: Tuple[str, ...]) -> List[int]:
    """RDR-NEG: every start index of ``run`` as a contiguous run of ``tokens`` (as _perf_excluded reads one)."""
    size = len(run)
    return [i for i in range(len(tokens) - size + 1) if size and tuple(tokens[i:i + size]) == run]


def _neg_verdict(rules: NegRules, title: str, surface: str, kinds: Optional[List[Any]] = None) -> Optional[str]:
    """RDR-NEG: the verdict of one title, in this order. 1: the families in order, their forms in order, every start
    on the title's tokens; a run of a bounded form followed by a token that is no size or number token is stopped
    (the search goes on); the first run that counts is the met family. 1b: a met "<noun> free" counts only when the
    title writes every "<noun> free" of it with one joiner (else followed). 1c: a met bounded run counts only
    with a word of the skincare group of the category lexicon's non_fragrance section in the title,
    read through category_gate.scan over the whole title now (else followed_size when sizes follow the
    run, at_end when the run ends the title; an empty lexicon holds too).
    2: nothing met: followed when a run was stopped, tag_only when a form stands in the surface after the title,
    else None. 3: strong (a concentration of NEG_STRONG in the title, its tokens or a text kind, or a token of
    NEG_STRONG_TOKENS). 4: set. 5: mixed (a perfume word outside the run). 6: the family's name (TURNED). Pure: no
    walk, no log, no I/O but the lexicon's read; an empty or non-text title gives None."""
    from app.services import category_gate as cg
    from app.services import price_service as ps

    if not isinstance(title, str) or not title:
        return None
    tokens = cg.normalize(title)
    met = None
    stopped = False
    for name, forms in rules.families:
        for run, bounded in forms:
            for start in _neg_starts(tokens, run):
                end = start + len(run)
                if bounded and not all(token in rules.units or any(ch.isdigit() for ch in token)
                                       for token in tokens[end:]):
                    stopped = True
                    continue
                met = (name, run, bounded, start, end)
                break
            if met is not None:
                break
        if met is not None:
            break
    if met is None:
        if stopped:
            return "followed"
        rest = surface[len(title):].strip() if isinstance(surface, str) and surface.startswith(title) else ""
        rest_tokens = cg.normalize(rest)
        if any(_neg_starts(rest_tokens, run) for _name, forms in rules.families for run, _bounded in forms):
            return "tag_only"
        return None
    name, run, bounded, start, end = met
    for noun, loose, tight in rules.tight:
        if run == (noun, "free"):
            text = unicodedata.normalize("NFKC", title).casefold()
            found = len(loose.findall(text))
            if found < 1 or found != len(tight.findall(text)):
                return "followed"
    if bounded and not any(group in NEG_OTHER_GROUPS for group, _term in cg.scan([title]).non_fragrance):
        return "followed_size" if end < len(tokens) else "at_end"
    texts = [title, " ".join(tokens)]
    for kind in kinds or ():
        if isinstance(kind, str):
            texts.extend((kind, " ".join(cg.normalize(kind))))
    if any(ps.extract_concentration(text) in NEG_STRONG for text in texts) or rules.strong_tokens & set(tokens):
        return "strong"
    if rules.sets & set(tokens):
        return "set"
    for words in rules.perfume:
        if any(at + len(words) <= start or at >= end for at in _neg_starts(tokens, words)):
            return "mixed"
    return name


def _log_neg(mode: str, perf: str, hosts: int, totals: Dict[str, int]) -> None:
    """RDR-NEG, switch not off, once per run right after the totals line: the neg_total line: the two modes, the
    version, the hosts with a turned product, turned (the eight families' sum), then each field of NEG_LOG_KEYS
    summed over the run's hosts. Fixed words and integers only."""
    values = [totals.get(key, 0) for key in NEG_LOG_KEYS]
    turned = sum(values[:len(NEG_FAMILIES)])
    logger.info("%s neg_total mode=%s version=%d perf=%s hosts=%d turned=%d fragrance_free=%d no_fragrance=%d "
                "unscented=%d perfume_free=%d sans_parfum=%d ar_without=%d ar_free_of=%d ar_unscented=%d followed=%d "
                "followed_size=%d at_end=%d strong=%d set=%d mixed=%d tag_only=%d error=%d", PREFIX, mode,
                NEG_RULES_VERSION, perf, hosts, turned, *values)


def _count_clean(walk: HostWalk, brand: str, title: str) -> None:
    """CK2a, switch not OFF: what the cleaner would change in the stored name and the
    stored brand of one kept product, as counts only. Nothing built or stored changes;
    any fault is counted clean_error and never reaches the host walk."""
    try:
        from app.services import kb_text_clean as ktc

        keys = []
        # bounds: build_product_row's name 1..256 and brand 1..128 (app/services/kb_service.py:543, :541)
        for side, text, bound in (("title", title, 256), ("brand", brand, 128)):
            kinds = ktc.changes(text)
            shown = ktc.display_text(text)
            if shown != text:
                keys.append("clean_%s_changed" % side)
            keys.extend("clean_%s_%s" % (side, k) for k in ktc.CHANGE_KINDS if k in kinds)
            if re.search(ktc.ENTITY_PATTERN, shown):
                keys.append("clean_%s_entity_left" % side)
            if text and not shown:
                keys.append("clean_%s_emptied" % side)
            if len(shown) > bound:
                keys.append("clean_%s_over_bound" % side)
    except Exception:  # noqa: BLE001 - a count never ends a host
        walk.bump("clean_error")
        return
    for key in keys:
        walk.bump(key)


def _copy_start(mode: str) -> Tuple[str, Any, Dict[str, Tuple[str, ...]]]:
    """RDR-COPY, switch not off, once per run: the rules (a fault, copy_rules_skipped, runs the walk as off; the
    setting is then not read) and the own-brand setting (a fault, copy_list_skipped, leaves it empty and the marks
    still act), a fault logged once with its type's name only; then the copy_list line with the setting's host
    count. Returns (mode, rules, hosts)."""
    rules: Any = None
    hosts: Dict[str, Tuple[str, ...]] = {}
    fault: Optional[BaseException] = None
    version = 0
    try:
        from scripts import copy_marks as cm

        rules = cm.rules()
        version = cm.COPY_MARKS_VERSION
        try:
            hosts = own_brand_hosts()
        except Exception as exc:  # noqa: BLE001 - a bad setting leaves the list empty
            fault = exc
    except Exception as exc:  # noqa: BLE001 - rules that do not build run the walk as off
        logger.warning("%s copy_rules_skipped (%s)", PREFIX, type(exc).__name__)
        return common.MODE_OFF, None, {}
    if fault is not None:
        logger.warning("%s copy_list_skipped (%s)", PREFIX, type(fault).__name__)
    logger.info("%s copy_list mode=%s hosts=%d version=%d", PREFIX, mode, len(hosts), version)
    return mode, rules, hosts


def _copy_note(walk: HostWalk, title: str, kinds: Optional[List[Any]], address: Optional[str], brand: str,
               options: Optional[List[Any]] = None) -> bool:
    """RDR-COPY, switch not off: the copy mark's verdict of one product into walk.copy (copy and its place or
    brand_type, noted and kind, stopped, genuine), and in the dry mode a sample within COPY_SAMPLE_CAPS (outcome,
    place, word, brand, title, seen; title and seen cut as a perf sample's title). Every count is applied after the
    verdict is whole. True only in the apply mode for the outcome copy. Never raises: a fault counts error."""
    try:
        from scripts import copy_marks as cm

        got = cm.verdict(walk.copy_rules, title, kinds, address, brand, own_brands=walk.copy_own, options=options)
        outcome = got.outcome
        if outcome == "copy":
            keys = ["copy", "brand_type" if got.family == "brand_type" else got.place]
        elif outcome == "noted":
            keys = ["noted", "kind"]
        else:
            keys = [outcome] if outcome is not None else []
        sample = None
        if walk.copy_mode == common.MODE_DRY and outcome is not None:
            cap = outcome if outcome in COPY_SAMPLE_CAPS else "held"
            taken = sum(1 for s in walk.copy_samples if (s[0] if s[0] in COPY_SAMPLE_CAPS else "held") == cap)
            if taken < COPY_SAMPLE_CAPS[cap]:
                sample = (outcome, got.place, got.family, _perf_title(brand), _perf_title(title),
                          _perf_title(got.seen))
        for key in keys:
            common.bump(walk.copy, key)
        if sample is not None:
            walk.copy_samples.append(sample)
        return walk.copy_mode == common.MODE_APPLY and outcome == "copy"
    except Exception:  # noqa: BLE001 - a fault in the unit never changes a walk
        common.bump(walk.copy, "error")
        return False


def _log_copy(walk: HostWalk, perf: str) -> List[int]:
    """RDR-COPY, switch not off, right after a host's host line: its copy line (the host, the perfume test's mode
    and counts only), then its dry samples. Returns the line's integers."""
    values = [walk.copy.get(key, 0) for key in COPY_LOG_KEYS]
    logger.info("%s copy host=%s perf=%s copy=%d title=%d kind=%d address=%d brand=%d option=%d brand_type=%d "
                "listed=%d noted=%d stopped=%d genuine=%d error=%d", PREFIX, walk.host, perf, *values)
    for outcome, place, word, brand, title, seen in walk.copy_samples:
        logger.info("%s copy_sample host=%s outcome=%s place=%s word=%s brand=%s title=%s seen=%s", PREFIX,
                    walk.host, outcome, place, word, brand, title, seen)
    return values


def _log_copy_total(mode: str, hosts: int, totals: Dict[str, int]) -> None:
    """RDR-COPY, switch not off, once per run after the totals line (and the neg line): the copy_total line (the
    hosts with a copy, then each field summed over the run's hosts). Fixed words and integers only."""
    values = [totals.get(key, 0) for key in COPY_LOG_KEYS]
    logger.info("%s copy_total mode=%s hosts=%d copy=%d title=%d kind=%d address=%d brand=%d option=%d brand_type=%d "
                "listed=%d noted=%d stopped=%d genuine=%d error=%d", PREFIX, mode, hosts, *values)


def _listing_house(walk: HostWalk, brand: str, title: str, page: Any, kinds: Optional[List[Any]],
                   address: Optional[str], options: Optional[List[Any]]) -> str:
    """CK2b-P2-5: the brand that a listing is filed under: the house that the filing rule reads from the title, else
    the shop's own. The rule hears whether that house fits: the title gives an id with it (a perfume may have no name
    but its house and a gender), and the copy mark meets nothing but another maker's name, which is what a wrong brand
    field looks like. Else, and while the copy mark is off, the listing stays as the shop wrote it."""

    def fits(house: str) -> bool:
        if walk.copy_mode == common.MODE_OFF or common.kb_leaf().kb_product_id(house.strip(), title) is None:
            return False
        from scripts import copy_marks as cm

        was, now = (cm.verdict(walk.copy_rules, title, kinds, address, name.strip(), own_brands=walk.copy_own,
                               options=options) for name in (brand, house))
        return now.outcome not in ("copy", "noted") and (was.outcome != "copy" or was.family == "maker")

    return walk.key_rule.house(walk.host, brand, title, page, fits)


def _leave_plain_out(rule: Any, rows: List[Dict[str, Any]]) -> None:
    """The stored products of the plain names' rule (RDR-PLAIN) leave the index of the filing rule: those to whose
    stored brand and name that rule gives this very id. The store key writes "El An" and "Elan" alike, so by its key a
    listing of the one could be filed under the other, or miss its own product because the key is no longer the key of
    one. The rule names no title that has an id today, so a product made with such an id stays, whatever the id looks
    like, for as long as today's rule stays as it is. A product that an older form of the rule named, and that the
    rule as it stands does not, stays too. Those that leave stay counted, and they still say which houses there are.
    This hangs on the filing step alone, not on the plain names' switch."""
    from scripts import feed_plain_names

    for row in rows:
        if row["id"] not in rule._names or feed_plain_names.plain_id(row["brand"], row["name"])[0] != row["id"]:
            continue
        # a name of the words that ids of both rules hold is one perfume with one id: other listings have that id too
        # and are held against this product, so it stays
        if not feed_plain_names._IN_PHRASES.issuperset(row["id"].split("|")[2].split("-")):
            rule._forget(row["id"])


def _plain_id(walk: HostWalk, brand: str, title: str, sold_as: Any) -> Optional[str]:
    """RDR-PLAIN, switch not off: the id of a title that has none today, given in apply only; ``sold_as`` is the page's
    options. A fault is counted and leaves today's result; the host's first one leaves its type name."""
    try:
        from scripts import feed_plain_names

        pid, kind, option = feed_plain_names.page_id(brand, title, sold_as)
        sample = (kind, pid or "-", _perf_title(brand), _perf_title(title + option))
    except Exception as exc:  # noqa: BLE001 - a new reading never ends a host
        common.bump(walk.plain, "error")
        walk.plain_fault = walk.plain_fault or type(exc).__name__
        return None
    common.bump(walk.plain, kind)
    if walk.plain_mode == common.MODE_APPLY:
        return pid
    if walk.plain[kind] <= (PLAIN_READ_CAP if kind in PLAIN_READ_KINDS else PLAIN_SAMPLE_CAP):
        walk.plain_samples.append(sample)
    return None


def _product(walk: HostWalk, brand: Any, title: str, gtins: List[Optional[str]], observed: Any, *,
             kinds: Optional[List[Any]] = None, address: Optional[str] = None,
             options: Optional[List[Any]] = None, page: Any = None, sold_as: Any = None) -> Optional[str]:
    """The juice id through the S81-14 identity helper; never a guessed brand. With the filing rule of CK2b-P2-5
    the row goes under the product that the rule names. page: the listing's page address or its last part, for that
    rule alone (address is the copy mark's and comes only while its switch is not off)."""
    kb = common.kb_leaf()
    if not isinstance(brand, str) or not brand.strip():
        walk.bump("no_brand")
        return None
    if walk.key_rule is not None:
        # CK2b-P2-5, first of all: the copy mark, the id and the row below all get the brand that the rule gives.
        brand = _listing_house(walk, brand, title, page, kinds, address, options)
    # RDR-COPY, switch not off: the copy mark asked of the brand to be stored, before any id or row.
    if walk.copy_mode != common.MODE_OFF and _copy_note(walk, title, kinds, address, brand.strip(), options):
        walk.bump("copy")
        return None
    pid = kb.kb_product_id(brand.strip(), title)
    plain = pid is None and walk.plain_mode != common.MODE_OFF
    if plain:
        pid = _plain_id(walk, brand.strip(), title, sold_as)
    if pid is None:
        walk.bump("no_identity")
        return None
    row = kb.build_product_row(id=pid, brand=brand.strip(), name=title, concentration=_conc(pid),
                               identity_confidence="high" if any(gtins) else "medium", updated_at=observed)
    if row is None:
        walk.bump("refused_by_builder")
        walk.refused_products += 1
        return None
    if walk.key_rule is not None and not plain:  # an id of RDR-PLAIN names the house and the gender already
        pid, _word = walk.key_rule.place(pid, brand.strip(), title, page)
        row = dict(row, id=pid)
    walk.product_rows.setdefault(pid, row)
    walk.pids.add(pid)
    walk.rules.named(pid, title)
    if walk.clean_mode != common.MODE_OFF:
        _count_clean(walk, brand.strip(), title)
    return pid


def _variant(walk: HostWalk, pid: str, ml: Any, gtin: Optional[str], sku: Any, observed: Any) -> Optional[str]:
    kb = common.kb_leaf()
    conc = _conc(pid)
    ml = _ml(ml)
    vid = kb.kb_variant_key(pid, conc, ml)
    if vid is None:
        walk.bump("no_variant")
        return None
    sku = sku if isinstance(sku, str) and 1 <= len(sku) <= SKU_MAX else None
    row = kb.build_variant_row(id=vid, product_id=pid, concentration=conc, size_ml=ml, gtin=gtin, sku=sku,
                               updated_at=observed)
    if row is None:
        walk.bump("refused_by_builder")
        return None
    walk.variant_rows.setdefault(vid, row)
    walk.rules.met(vid, sku)
    return vid


def _offers(walk: HostWalk, vid: str, ml: Any, amount: Any, list_amount: Any, currency: str, rung: str,
            url: Optional[str], in_stock: Any, observed: Any) -> None:
    """One offer row, or the sale / list pair when a higher list price is known
    (both stamped with the page's ONE observation time)."""
    kb = common.kb_leaf()
    if url is None:
        walk.bump("off_host")
        return
    ml = _ml(ml)
    if (isinstance(list_amount, (int, float)) and isinstance(amount, (int, float))
            and list_amount > amount):
        pairs = [("sale", amount), ("list", list_amount)]
    else:
        pairs = [("unknown", amount)]
    market = walk.rules.market(walk.row.get("country"))
    for kind, value in pairs:
        row = kb.build_offer_row(variant_id=vid, merchant_id=walk.host, market=market,
                                 amount=value, observed_currency=currency, evidence_rung=rung,
                                 canonical_url=url, captured_at=observed, size_ml=ml, list_vs_sale=kind,
                                 in_stock=in_stock if isinstance(in_stock, bool) else None)
        if row is None:
            walk.bump("refused_by_builder")
            continue
        walk.offer_rows.append(row)


def _strict_sizes(title: str, variants: List[Dict[str, Any]], walk: Optional[HostWalk] = None) -> List[Optional[int]]:
    """Strict mode: each variant's size from its own title, the product title only
    for a one-variant product; the values the variant ids are built from."""
    sizes: List[Optional[int]] = []
    for v in variants:
        vtitle = v.get("title") if isinstance(v.get("title"), str) else ""
        ml = _size_ml(walk, vtitle)
        if ml is None and len(variants) == 1:
            ml = _size_ml(walk, title)
        sizes.append(_ml(ml))
    return sizes if walk is None else walk.rules.sizes(title, [v.get("title") for v in variants], sizes)


def _map_variants_strict(walk: HostWalk, pid: str, title: str, variants: List[Dict[str, Any]],
                         gtins: List[Optional[str]], currency: str, url: Optional[str], observed: Any) -> None:
    """Strict mode: a variant whose size another variant of the same product shares
    (no size counts as one value) is refused with no row; the product counts
    ``size_collision`` once and ``size_collision_variants`` once per refused variant."""
    from app.services import price_service as ps

    sizes = _strict_sizes(title, variants, walk)
    shared = {ml for ml in sizes if sizes.count(ml) > 1}
    if shared:
        walk.bump("size_collision")
    for v, gtin, ml in zip(variants, gtins, sizes, strict=True):
        if ml in shared:
            walk.bump("size_collision_variants")
            continue
        vid = _variant(walk, pid, ml, gtin, v.get("sku"), observed)
        if vid is None:
            continue
        amount = ps.parse_money(v.get("price"), currency)
        compare = ps.parse_money(v.get("compare_at_price"), currency) if v.get("compare_at_price") else None
        if amount is None:
            walk.bump("no_price")
            continue
        # The rung stays expected_missing: the meta check names the shop's currency, not each price's.
        _offers(walk, vid, ml, amount, compare, currency, "expected_missing", url, v.get("available"), observed)


def map_shopify(walk: HostWalk, origin: str, product: Any, currency: str, observed: Any) -> None:
    from app.services import price_service as ps

    kb = common.kb_leaf()
    if not isinstance(product, dict):
        return
    walk.products += 1
    title = product.get("title") if isinstance(product.get("title"), str) else ""
    tags = product.get("tags")
    tags = " ".join(tags) if isinstance(tags, list) else (tags if isinstance(tags, str) else "")
    ptype = product.get("product_type") if isinstance(product.get("product_type"), str) else ""
    if not _guards(walk, title, " ".join((title, ptype, tags)), product=product, kinds=[ptype]):
        return
    if walk.rules.leaves_out(product):
        return
    variants = [v for v in (product.get("variants") or []) if isinstance(v, dict)]
    gtins = [str(v.get("barcode")) if kb.gtin_check_digit_ok(str(v.get("barcode") or "")) else None
             for v in variants]
    copy_kinds: Optional[List[Any]] = None
    copy_address: Optional[str] = None
    copy_options: Optional[List[Any]] = None
    if walk.copy_mode != common.MODE_OFF:
        # RDR-COPY: the kinds are the product type and each tag, the address is the handle, the options are the
        # variants' titles (switch not off only).
        raw_tags = product.get("tags")
        tags_list = raw_tags.split(",") if isinstance(raw_tags, str) else raw_tags
        copy_kinds = [ptype] + ([t.strip() for t in tags_list if isinstance(t, str)] if isinstance(tags_list, list)
                                else [])
        copy_address = product.get("handle") if isinstance(product.get("handle"), str) else None
        copy_options = [v.get("title") for v in variants]
    variants, gtins = walk.rules.options(title, variants, gtins, lambda text: _ml(_size_ml(walk, text)))
    pid = _product(walk, product.get("vendor"), title, gtins, observed, kinds=copy_kinds, address=copy_address,
                   options=copy_options, sold_as=variants,
                   page=product.get("handle") if walk.key_rule is not None else None)
    if pid is None:
        return
    walk.kept += 1
    walk.sample(title, product.get("vendor"))
    if walk.text is not None:
        walk.text.shopify(product, title, _conc(pid))
    handle = product.get("handle") if isinstance(product.get("handle"), str) else ""
    url = kb.canonical_offer_url(origin + "/products/" + handle) if handle else None
    if walk.strict:
        _map_variants_strict(walk, pid, title, variants, gtins, currency, url, observed)
        return
    for v, gtin in zip(variants, gtins, strict=True):
        vtitle = v.get("title") if isinstance(v.get("title"), str) else ""
        ml = _size_ml(walk, title + " " + vtitle)
        vid = _variant(walk, pid, ml, gtin, v.get("sku"), observed)
        if vid is None:
            continue
        amount = ps.parse_money(v.get("price"), currency)
        compare = ps.parse_money(v.get("compare_at_price"), currency) if v.get("compare_at_price") else None
        if amount is None:
            walk.bump("no_price")
            continue
        # The feed is currency-blind: the registry currency labels it, never the rung platform_api.
        _offers(walk, vid, ml, amount, compare, currency, "expected_missing", url, v.get("available"), observed)


def _on_host(url: Optional[str], host: str) -> Optional[str]:
    """``url`` when its host is the merchant host or a subdomain of it."""
    if url is None:
        return None
    try:
        h = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return None
    return url if (h == host or h.endswith("." + host)) else None


def _woo_sale_list(prices: Dict[str, Any], amount: Any) -> Tuple[Any, Any]:
    """(amount, list amount): the sale / list pair when the minor-unit sale price
    is below the regular one, else (amount, None)."""
    from app.services import woocommerce_service as ws

    try:
        regular, sale = prices.get("regular_price"), prices.get("sale_price")
        if regular not in (None, "") and sale not in (None, "") and int(str(sale)) < int(str(regular)):
            return (ws._amount_from_prices(dict(prices, price=sale)),
                    ws._amount_from_prices(dict(prices, price=regular)))
    except (TypeError, ValueError):
        pass
    return amount, None


def _fold(text: str) -> str:
    """A brand term or a house as it is compared: casefold, ``&`` -> ``and``, every
    run of punctuation or whitespace -> one space, stripped."""
    return _FOLD_RUN.sub(" ", text.casefold().replace("&", " and ")).strip()


def _arabic_script(text: str) -> bool:
    return any(lo <= ord(ch) <= hi for ch in text for lo, hi in _ARABIC_BLOCKS)


def _attr_houses() -> FrozenSet[str]:
    """The houses a brand attribute term may name, folded: the lexicon's ``houses``
    (through the category gate's loader) and the price service's fragrance brand
    keywords."""
    from app.services import category_gate as cg
    from app.services import price_service as ps

    lexicon = cg.load_lexicon()
    names = [" ".join(getattr(term, "tokens", ()) or ()) for term in getattr(lexicon, "terms", ()) or ()
             if getattr(term, "section", None) == "fragrance" and getattr(term, "group", None) == "houses"]
    names.extend(ps.FRAGRANCE_BRAND_KEYWORDS)
    # The list is used with its Latin entries only: an entry holding an Arabic-script
    # character is left out, so an Arabic-script term waits brand_attr_unresolved.
    return frozenset(f for f in (_fold(n) for n in names if isinstance(n, str) and not _arabic_script(n)) if f)


def _run_in(words: List[str], parts: List[str]) -> bool:
    """True when ``parts`` occur in ``words`` as one run of whole words."""
    n = len(parts)
    return n > 0 and any(words[i:i + n] == parts for i in range(len(words) - n + 1))


def _names_other_house(title: str, house: str, houses: FrozenSet[str]) -> bool:
    """True when the title names, as whole words, a house of ``houses`` whose words
    neither equal, contain nor are contained in the words of ``house``."""
    words = _fold(title).split()
    mine = house.split()
    for other in houses:
        theirs = other.split()
        if not _run_in(theirs, mine) and not _run_in(mine, theirs) and _run_in(words, theirs):
            return True
    return False


def _broad_words(text: str) -> List[str]:
    """A title, a term or a house in the broad form: HTML entities unescaped, ``&`` read as ``and``,
    the category gate's normalisation (Latin accents stripped, casefolded, Arabic letter forms
    folded, every other non-letter, non-digit a separator), the word ``and`` dropped."""
    from app.services import category_gate as cg

    return [w for w in cg.normalize(html.unescape(text).replace("&", " and ")) if w != "and"]


def _broad_houses() -> FrozenSet[Tuple[str, ...]]:
    """Every house of the lexicon (its Arabic-script spellings included, as its loader tokenised
    them) and every fragrance brand keyword, in the broad form."""
    from app.services import category_gate as cg
    from app.services import price_service as ps

    lexicon = cg.load_lexicon()
    forms = {tuple(t for t in (getattr(term, "tokens", ()) or ()) if t != "and")
             for term in getattr(lexicon, "terms", ()) or ()
             if getattr(term, "section", None) == "fragrance" and getattr(term, "group", None) == "houses"}
    forms.update(tuple(_broad_words(k)) for k in ps.FRAGRANCE_BRAND_KEYWORDS if isinstance(k, str))
    return frozenset(f for f in forms if f)


def _broad_other_house(title: str, term: str, broad_houses: FrozenSet[Tuple[str, ...]]) -> bool:
    """True when the title in the broad form names, as whole words, a house of ``broad_houses`` that
    is not the term's own house (the same broad form, or contained in it, or containing it): the
    printed spellings the folded test does not read (an accent, an ampersand, an HTML entity, an
    Arabic-script spelling)."""
    words = _broad_words(title)
    own = _broad_words(term)
    for house in broad_houses:
        parts = list(house)
        if not _run_in(parts, own) and not _run_in(own, parts) and _run_in(words, parts):
            return True
    return False


def _brand_attribute(attr: Any) -> bool:
    """The live Woo service's name test: ``taxonomy`` ``pa_brand`` or ``name``
    ``brand`` (stripped, casefolded)."""
    if not isinstance(attr, dict):
        return False
    taxonomy, label = attr.get("taxonomy"), attr.get("name")
    return ((isinstance(taxonomy, str) and taxonomy.strip().casefold() == "pa_brand")
            or (isinstance(label, str) and label.strip().casefold() == "brand"))


def _woo_attr_brand(product: Dict[str, Any], title: str, houses: FrozenSet[str],
                    broad_houses: FrozenSet[Tuple[str, ...]]) -> Tuple[Optional[str], str]:
    """The brand a Woo product's attributes give (pure): (the term as the shop wrote
    it, stripped, ``brand_from_attr``) when exactly one attribute passes the name
    test and carries exactly one term that holds no format or control character
    and whose folded text is a house of ``houses``, and the title names no other
    house (``_names_other_house`` over ``houses``, ``_broad_other_house`` over
    ``broad_houses``); else (None, the reason the product waits). Categories,
    tags, descriptions and every other attribute are never read."""
    attrs = product.get("attributes")
    picked = [a for a in (attrs if isinstance(attrs, list) else []) if _brand_attribute(a)]
    if not picked:
        return None, "brand_attr_missing"
    if len(picked) > 1:
        return None, "brand_attr_ambiguous"
    terms = picked[0].get("terms")
    term = terms[0] if isinstance(terms, list) and len(terms) == 1 else None
    text = term.get("name") if isinstance(term, dict) else None
    if not isinstance(text, str) or not text.strip():
        return None, "brand_attr_ambiguous"
    # A term holding a format or control character (an invisible mark) is never resolved or stored.
    if any(unicodedata.category(ch) in ("Cf", "Cc") for ch in text):
        return None, "brand_attr_unresolved"
    house = _fold(text)
    if house not in houses:
        return None, "brand_attr_unresolved"
    if _names_other_house(title, house, houses) or _broad_other_house(title, text, broad_houses):
        return None, "brand_attr_conflict"
    return text.strip(), "brand_from_attr"


def _load_spellings(walk: HostWalk) -> None:
    """WB2, apply mode, once per Woo host walk when its house lists are built: the reviewed file (a refused file
    resolves nothing; its reason word is logged once at the end of the walk)."""
    spellings, new_houses, reason = brand_spellings(walk.houses or frozenset())
    walk.spellings, walk.new_houses, walk.spell_refused = spellings, new_houses, reason
    walk.new_broad = frozenset(f for f in (tuple(_broad_words(h)) for h in new_houses.values()) if f)
    walk.spell_loaded = len(spellings) + len(new_houses)


def _waiting_term(product: Dict[str, Any]) -> Optional[str]:
    """WB2: the first brand attribute's first term as the shop wrote it, for a product that waits
    brand_attr_unresolved; None when it holds a format or control character (that test stays first)."""
    attrs = product.get("attributes")
    picked = [a for a in (attrs if isinstance(attrs, list) else []) if _brand_attribute(a)]
    terms = picked[0].get("terms") if picked else None
    term = terms[0] if isinstance(terms, list) and terms else None
    text = term.get("name") if isinstance(term, dict) else None
    if not isinstance(text, str) or not text.strip():
        return None
    if any(unicodedata.category(ch) in ("Cf", "Cc") for ch in text):
        return None
    return text


def _names_new_house(walk: HostWalk, title: str, own: str) -> bool:
    """WB2: the attribute rule's two conflict tests over the reviewed file's houses, ``own`` standing as the
    product's own house (its fold for the folded test, its text for the broad test)."""
    return (_names_other_house(title, _fold(own), frozenset(walk.new_houses))
            or _broad_other_house(title, own, walk.new_broad))


def _spelling_brand(walk: HostWalk, product: Dict[str, Any], title: str) -> Optional[str]:
    """WB2, apply mode, a product that waits brand_attr_unresolved: the house of the spelling row whose term
    has the term's fold (brand_from_spelling), or the term as written, stripped, when its fold is a new
    house's (brand_from_new_house), if the title names no other house of the list or of the file with that
    house as the product's own; another house named: None, counted spelling_conflict."""
    text = _waiting_term(product)
    fold = _fold(text) if text is not None else ""
    if fold in walk.spellings:
        house, count = walk.spellings[fold], "brand_from_spelling"
    elif fold in walk.new_houses:
        house, count = text.strip(), "brand_from_new_house"
    else:
        return None
    if (_names_other_house(title, _fold(house), walk.houses or frozenset())
            or _broad_other_house(title, house, walk.broad_houses) or _names_new_house(walk, title, house)):
        walk.bump("spelling_conflict")
        return None
    walk.bump(count)
    return house


def _record_term(walk: HostWalk, product: Dict[str, Any], title: str) -> None:
    """WB2, dry mode: a waiting term under its fold, with the title for the conflict flag (log only: no count,
    no row, no report entry)."""
    text = _waiting_term(product)
    if text is not None:
        walk.waiting.append((_fold(text), text, title))


def _take_attr_brand(walk: HostWalk, product: Dict[str, Any], title: str) -> Optional[str]:
    """Switch ON, a Woo product whose ``brands`` field names no brand: the
    attribute's brand, counted ``brand_from_attr``; or None, counted
    ``brand_attr_wait`` and its reason (``_product`` then counts ``no_brand``).
    WB2: in the apply mode the reviewed file's houses join the conflict tests and a
    product that waits brand_attr_unresolved may take a reviewed brand; in the dry
    mode its term is recorded for the run's term lines."""
    if walk.houses is None:
        walk.houses = _attr_houses()
        walk.broad_houses = _broad_houses()
        if walk.spell_mode == common.MODE_APPLY:
            _load_spellings(walk)
    brand, outcome = _woo_attr_brand(product, title, walk.houses, walk.broad_houses)
    if brand is not None and walk.new_houses and _names_new_house(walk, title, brand):
        brand, outcome = None, "brand_attr_conflict"
    walk.bump(outcome)
    if brand is None:
        walk.bump("brand_attr_wait")
        if outcome == "brand_attr_unresolved" and walk.spell_mode == common.MODE_APPLY:
            return _spelling_brand(walk, product, title)
        if outcome == "brand_attr_unresolved" and walk.spell_mode == common.MODE_DRY:
            _record_term(walk, product, title)
    return brand


def _suggest_houses() -> List[Tuple[List[str], str]]:
    """WB2, dry mode: the Latin houses of the list as it writes them, each with its broad form, in the order a
    suggestion prints them: the lexicon's houses in file order, then the fragrance brand keywords by code
    point."""
    from app.services import category_gate as cg
    from app.services import price_service as ps

    try:
        names = list(json.loads(cg.lexicon_path().read_text(encoding="utf-8"))["fragrance"]["houses"])
    except Exception:  # noqa: BLE001 - an unreadable lexicon suggests from the keywords only
        names = []
    names.extend(sorted(k for k in ps.FRAGRANCE_BRAND_KEYWORDS if isinstance(k, str)))
    out = []
    for name in names:
        if isinstance(name, str) and not _arabic_script(name):
            form = _broad_words(name)
            if form:
                out.append((form, name))
    return out


def _suggested_house(text: str, cands: List[Tuple[List[str], str]]) -> Optional[str]:
    """WB2, dry mode: the house a waiting term suggests, as the list writes it: the Latin house whose broad
    form equals the term's; failing that, the one maximal Latin house that the term's broad form holds as a
    run of whole words (a held house inside another held house is that house); else None."""
    words = _broad_words(text)
    for form, name in cands:
        if form == words:
            return name
    held = [form for form, _ in cands if _run_in(words, form)]
    top = {tuple(form) for form in held if not any(other != form and _run_in(other, form) for other in held)}
    if len(top) != 1:
        return None
    (only,) = top
    return next(name for form, name in cands if tuple(form) == only)


def _flag_conflict(walk: HostWalk, title: str, house: Optional[str]) -> int:
    """WB2, dry mode: 1 when the title names a house of the list other than the suggested house under the
    attribute rule's two tests (no suggestion: any house of the list), else 0."""
    own = house or ""
    named = (_names_other_house(title, _fold(own), walk.houses or frozenset())
             or _broad_other_house(title, own, walk.broad_houses))
    return 1 if named else 0


def _add_terms(terms: Dict[str, List[Any]], walk: HostWalk) -> None:
    """WB2, dry mode: one Woo host walk's waiting terms into the run's table (fold -> [count, the suggested
    house or None, the conflict flag]); the suggestion is the first term's recorded under the fold in the
    run."""
    cands = _suggest_houses() if walk.waiting else []
    for fold, text, title in walk.waiting:
        entry = terms.get(fold)
        if entry is None:
            entry = terms[fold] = [0, _suggested_house(text, cands), 0]
        entry[0] += 1
        entry[2] = entry[2] or _flag_conflict(walk, title, entry[1])


def _log_terms(terms: Dict[str, List[Any]]) -> None:
    """WB2, dry mode, once per run right after the totals line: one INFO line per waiting fold, the most
    frequent first (count descending, then the fold by code point), at most TERM_LINES_MAX lines, the fold cut
    to its first TERM_CUT characters (a space left at the end of the cut dropped); no other page text."""
    for fold, (count, house, flag) in sorted(terms.items(), key=lambda kv: (-kv[1][0], kv[0]))[:TERM_LINES_MAX]:
        cut = fold[:TERM_CUT].rstrip(" ")
        logger.info("%s wb2_term count=%d conflict=%d house=%s term=%s", PREFIX, count, flag, house or "-", cut)


def _cat_group(title: str, kinds: List[Any]) -> str:
    """CAT-1: the group of one product: category_gate.scan over the title alone and, only when the title has no
    hit, ONE scan over the kinds in their order; then the first of CAT_GROUPS that hit, else other when any group
    hit, else none."""
    from app.services import category_gate as cg

    groups = {group for group, _term in cg.scan([title]).non_fragrance}
    if not groups and kinds:
        groups = {group for group, _term in cg.scan(list(kinds)).non_fragrance}
    for group in CAT_GROUPS:
        if group in groups:
            return group
    return "other" if groups else "none"


def _cat_note(walk: HostWalk, drop: str, title: str, surface: str, product: Any,
              kinds: Optional[List[Any]]) -> None:
    """CAT-1, switch on: one product _guards dropped (non_fragrance or accessory) into the host's category counts,
    walk.cat and walk.cat_kinds (never walk.counts). Its kinds: the str ones the reader passed, else the surface's
    text after the title (the empty text when the surface does not start with the title). Every count of the
    product is applied after all its values are computed; a fault is counted error and nothing else (a
    non_fragrance drop stays in dropped)."""
    try:
        if drop == "non_fragrance":
            common.bump(walk.cat, "dropped")
        if kinds is None:
            kinds = [surface[len(title):].strip() if surface.startswith(title) else ""]
        texts = [kind for kind in kinds if isinstance(kind, str)]
        group = _cat_group(title, texts)
        keys: List[str] = []
        folds: List[str] = []
        if drop == "accessory":
            if group in CAT_GROUPS:
                keys.append("acc_" + group)
        else:
            keys.append(group)
            if group in CAT_GROUPS and isinstance(product, dict):
                variants = product.get("variants")
                variants = [v for v in variants if isinstance(v, dict)] if isinstance(variants, list) else []
                variations = product.get("variations")
                if len(variants) > 1 or (isinstance(variations, list) and len(variations) > 1):
                    keys.append(group + "_multi")
                kb = common.kb_leaf()
                if any(kb.gtin_check_digit_ok(str(v.get("barcode") or "")) for v in variants):
                    keys.append(group + "_gtin")
            folds = sorted({_fold(text) for text in texts} - {""}) or [""]
        for key in keys:
            common.bump(walk.cat, key)
        for fold in folds:
            common.bump(walk.cat_kinds, fold)
    except Exception:  # noqa: BLE001 - a count never ends a host
        common.bump(walk.cat, "error")


def _log_cat(totals: Dict[str, int], kinds: Dict[str, List[int]]) -> None:
    """CAT-1, switch on, once per run after the totals line (and the wb2_term lines): the cat_total line (each field
    summed over the run's hosts), then one INFO line per kind of the run's non_fragrance drops (its drops, its
    hosts, the group of the name alone), the most frequent first (count descending, then the fold by code point),
    at most CAT_KIND_LINES_MAX lines, the fold cut to its first TERM_CUT characters (a space left at the end of the
    cut dropped; the empty one written -); no other page text."""
    logger.info("%s cat_total dropped=%d makeup=%d makeup_multi=%d makeup_gtin=%d haircare=%d haircare_multi=%d "
                "haircare_gtin=%d skincare=%d skincare_multi=%d skincare_gtin=%d other=%d none=%d acc_makeup=%d "
                "acc_haircare=%d acc_skincare=%d error=%d", PREFIX, *[totals.get(key, 0) for key in CAT_LOG_KEYS])
    for fold, (count, hosts) in sorted(kinds.items(), key=lambda kv: (-kv[1][0], kv[0]))[:CAT_KIND_LINES_MAX]:
        group = _cat_group(fold, []) if fold else "none"
        cut = fold[:TERM_CUT].rstrip(" ")
        logger.info("%s cat_kind count=%d hosts=%d group=%s kind=%s", PREFIX, count, hosts, group, cut or "-")


def map_woo(walk: HostWalk, product: Any, row_cur: Optional[str], observed: Any) -> None:
    from app.services import price_service as ps
    from app.services import woocommerce_service as ws

    kb = common.kb_leaf()
    if not isinstance(product, dict):
        return
    walk.products += 1
    name = product.get("name") if isinstance(product.get("name"), str) else ""
    cat_names = [c.get("name", "") for c in (product.get("categories") or []) if isinstance(c, dict)]
    cats = " ".join(cat_names)
    if not _guards(walk, name, name + " " + cats, product=product, kinds=cat_names):
        return
    prices = product.get("prices") if isinstance(product.get("prices"), dict) else {}
    if ws._woo_variable_spread(prices):
        walk.bump("variable_spread")
        return
    code = ps._resolve_iso_currency(prices.get("currency_code"))
    rung = "platform_api"
    if code is None:
        code, rung = row_cur, "expected_missing"
    if code is None:
        walk.bump("currency_unknown")
        return
    brands = product.get("brands")
    brand = (brands[0].get("name")
             if isinstance(brands, list) and brands and isinstance(brands[0], dict) else None)
    if walk.woo_attr and not (isinstance(brand, str) and brand.strip()):
        brand = _take_attr_brand(walk, product, name)
    copy_kinds: Optional[List[Any]] = None
    copy_address: Optional[str] = None
    if walk.copy_mode != common.MODE_OFF:
        # RDR-COPY: the kinds are the category names and each tag name (dict items only), the address is the
        # permalink (switch not off only).
        tags = product.get("tags")
        tag_dicts = tags if isinstance(tags, list) else []
        copy_kinds = cat_names + [t.get("name", "") for t in tag_dicts if isinstance(t, dict)]
        copy_address = product.get("permalink") if isinstance(product.get("permalink"), str) else None
    several = None
    if walk.plain_mode != common.MODE_OFF:
        # RDR-PLAIN: a page of several goods that tells none of them has an option without a text
        several = product.get("variations") or ([{}] if product.get("type") in ("variable", "grouped") else None)
    pid = _product(walk, brand, name, [], observed, kinds=copy_kinds, address=copy_address, sold_as=several,
                   page=product.get("permalink") if walk.key_rule is not None else None)
    if pid is None:
        return
    walk.kept += 1
    walk.sample(name, brand)
    if walk.text is not None:
        walk.text.woo(product, name, _conc(pid))
    if walk.words is not None:
        walk.words.take(pid, product)
    ml = walk.rules.size(name, _size_ml(walk, name))
    walk.rules.page(name, product, ml)
    vid = _variant(walk, pid, ml, None, product.get("sku"), observed)
    if vid is None:
        return
    # The Store API amounts are minor units (currency_minor_unit): the service's own reader divides.
    amount = ws._amount_from_prices(prices)
    if amount is None:
        walk.bump("no_price")
        return
    amount, list_amount = _woo_sale_list(prices, amount)
    permalink = product.get("permalink")
    url = _on_host(kb.canonical_offer_url(permalink) if isinstance(permalink, str) else None, walk.host)
    _offers(walk, vid, ml, amount, list_amount, code, rung, url, product.get("is_in_stock"), observed)


async def _probe_currency(walk: HostWalk, fetcher: Any, origin: str, handles: List[str], row_cur: str,
                          now: Any) -> bool:
    """False when a probed handle's self-declared price_currency disagrees with
    the registry currency (the host then ends with no row). A probe that cannot
    be read is noted ``currency_unprobed`` and the walk continues."""
    from app.services import price_service as ps

    for handle in handles[:currency_probes()]:
        url = origin + "/products/" + handle + ".json"
        if isinstance(fetcher, RetryOnce):  # RDR-RETRY: a probe is never asked again
            res = await fetcher.once(url, walk.row, now, timeout=FEED_TIMEOUT)
        else:
            res = await fetcher.get(url, walk.row, now, timeout=FEED_TIMEOUT)
        data = _json(res.body) if (res.gate is None and common.ok_status(res.status)) else None
        variants = ((data or {}).get("product") or {}).get("variants") if isinstance(data, dict) else None
        if not isinstance(variants, list):
            walk.note("currency_unprobed")
            continue
        for v in variants:
            code = ps._resolve_iso_currency(v.get("price_currency")) if isinstance(v, dict) else None
            if code is not None and code != row_cur:
                return False
    return True


def _shopify_delay(row: Dict[str, Any]) -> float:
    """Strict mode: the wait before each request to a Shopify host, the stored
    crawl delay when it is larger than FEED_WALKER_SHOPIFY_DELAY_SECONDS."""
    from app.services import robots_registry as rr

    return max(rr._stored_crawl_delay(row) or 0.0, shopify_delay_seconds())


def _retry_after_word(headers: Any) -> str:
    """RDR-THROTTLE: a throttled answer's Retry-After as a log value, never its text: its seconds 0..RETRY_AFTER_MAX
    as an integer, "over" for more, "date" for an HTTP date, "other" for anything else, "none" when absent."""
    from email.utils import parsedate_to_datetime
    from app.services import robots_registry as rr

    text = rr._header(headers, "retry-after").strip()
    if not text:
        return "none"
    if _RETRY_DIGITS.fullmatch(text):
        digits = text.lstrip("0") or "0"
        return "over" if len(digits) > 6 or int(digits) > RETRY_AFTER_MAX else digits
    try:
        when = parsedate_to_datetime(text)
    except Exception:  # noqa: BLE001 - an unreadable header is a fixed word
        return "other"
    return "date" if when is not None else "other"


def _body_word(body: Any) -> str:
    """RDR-RETRY: the kind of a 429's body as a log value, never its text: "empty", "html" when it opens with a tag or
    holds a page's, else "plain". The body decides, not its content type (plain words are often labelled a page)."""
    text = body.strip() if isinstance(body, str) else ""
    if not text:
        return "empty"
    return "html" if text.startswith("<") or _PAGE_TAG.search(text) else "plain"


def _note_list_end(walk: HostWalk, res: Any, url: str) -> None:
    """RDR-SMALL: what kind of answer ended the list asked at ``url`` (called only while walk.list_end_on): its status
    (0: no answer), _body_word of its body, whether a redirect had sent the reading on, and at a WooCommerce host
    feed_row_rules.front_mark (0: not seen). For a bad_feed, at a WooCommerce host for throttled and challenge too.
    Never a request, never an address or a text; a fault is one WARNING with its type name, and the reason stays."""
    try:
        woo = walk.entry.get("mechanism") == "woo_store_json"
        if walk.reason != "bad_feed" and not (woo and walk.reason in ("throttled", "challenge")):
            return
        status = res.status if isinstance(res.status, int) else 0
        mark = woo and feed_row_rules.front_mark(res.body)
        walk.list_end = (status, _body_word(res.body), int(res.url != url), int(mark))
    except Exception as exc:  # noqa: BLE001 - a line for the log never changes a reading
        logger.warning("%s list_end_skipped host=%s (%s)", PREFIX, walk.host, type(exc).__name__)


def _note_throttle(walk: HostWalk, res: Any, at: str) -> None:
    """RDR-THROTTLE: keep a throttled answer's status and Retry-After word on the walk (called only while
    walk.throttle_on); never a request, never header text, never raises."""
    try:
        status = res.status if isinstance(res.status, int) else 0
        retry = _retry_after_word(res.headers)
    except Exception:  # noqa: BLE001 - the log helper never changes the walk's reason
        status, retry = 0, "other"
    walk.throttle_status = status
    walk.throttle_retry = retry
    walk.throttle_at = at


def _address_tag(found: Any) -> str:
    """RDR-REFUSAL-NOTE: what the line writes for an internet address: [ip:xxxx], with the first four signs of a digest
    of its one normal spelling, so that two lines can be compared without the address. An IPv4 address that is written
    as an IPv6 one (::ffff:) counts as the IPv4 address; a text that is no address counts as it stands."""
    text = found.group()
    for spelling in (text, text.strip(":")):  # a colon beside an address is not part of it
        try:
            address = ipaddress.ip_address(spelling)
        except ValueError:
            continue
        text = str(getattr(address, "ipv4_mapped", None) or address)
        break
    return "[ip:%s]" % hashlib.sha256(text.encode("utf-8")).hexdigest()[:4]


def _refusal_text(value: Any, cut: int) -> str:
    """RDR-REFUSAL-NOTE: a text of a refusal for its line: white space made single, characters that show
    nothing (Unicode's classes C) dropped, every internet address written as its tag (_address_tag), then its first
    ``cut`` characters."""
    # 20 * cut: a bound for the steps below; a text of nothing but addresses still fills the cut
    text = " ".join(value.split())[:20 * cut] if isinstance(value, str) else ""
    text = "".join(ch for ch in text if not unicodedata.category(ch).startswith("C"))
    return _NET_ADDRESS.sub(_address_tag, " ".join(text.split()))[:cut].rstrip(" ")


def _refusal_headers(headers: Any) -> Tuple[str, str]:
    """RDR-REFUSAL-NOTE: the values of REFUSAL_HEADERS that a refusal carries, in that order, as JSON text, and the
    names of all its headers, sorted, with commas between them ("+3" at the end: three more names were left out)."""
    held: Dict[str, str] = {}
    for key, value in headers.items():
        held.setdefault(str(key).strip().lower(), str(value))
    values = {name: _refusal_text(held[name], REFUSAL_VALUE_CUT) for name in REFUSAL_HEADERS if name in held}
    names = sorted(_NO_NAME_SIGN.sub("?", _refusal_text(name, REFUSAL_NAME_CUT)) for name in held)
    if len(names) > REFUSAL_NAMES:
        names[REFUSAL_NAMES:] = ["+%d" % (len(names) - REFUSAL_NAMES)]
    return json.dumps(values, ensure_ascii=False, separators=(",", ":")), ",".join(names) or "-"


def _note_refusal(walk: HostWalk, fetcher: Any, res: Any, at: str, page: int) -> None:
    """RDR-REFUSAL-NOTE: one line with what a refusal itself says, written where its answer ends the shop as throttled:
    the status, the request it answers (``at`` and ``page``; 0: the meta page), the requests that the run had sent
    before that one in this shop's walk and to all shops of its kind (these among them; a redirect's hops are not
    counted), the whole seconds since its start time, the values of REFUSAL_HEADERS, the first characters of the body
    and the names of all headers. Log only: it asks nothing, waits for nothing and stores nothing, and a fault is one
    WARNING with its type name."""
    if walk.run_before is None:
        return
    try:
        began, sent, sent_kind = walk.run_before
        before = fetcher.requests - 1 - sent
        before_kind = sent_kind + before
        values, names = _refusal_headers(res.headers)
        body = json.dumps(_refusal_text(res.body, REFUSAL_BODY_CUT), ensure_ascii=False)
        seconds = (common._now() - began).total_seconds()
        logger.info("%s refusal host=%s status=%d at=%s page=%d shop_before=%d kind=%s kind_before=%d seconds=%d "
                    "values=%s body=%s names=%s", PREFIX, walk.host, res.status, at, page, before,
                    walk.entry.get("mechanism"), before_kind, seconds, values, body, names)
    except Exception as exc:  # noqa: BLE001 - a line for the log never changes a reading
        logger.warning("%s refusal_skipped host=%s (%s)", PREFIX, walk.host, type(exc).__name__)


class ThrottleStop:
    """RDR-THROTTLE: one run's throttle stop over the run's one host order, the relay's sampled stop. It is asked only
    at a Shopify host's first request (ask), so a host of another reader and a Shopify host that a gate of its own
    ends before any request are never seen: never numbered, never counted, never a reset. After each host's host
    and throttle lines, after() counts the row of THROTTLE_STOP_AFTER refusals at pages=0 (RDR-RETRY: a host that
    got a second ask is one until its first page is read, whatever ended it), trips the stop, or lifts it on a sample
    that is no such refusal. Dry (a truthy switch) decides exactly as apply and walks every host; a host apply would
    skip then changes nothing by its own outcome."""

    def __init__(self, mode: str) -> None:
        self.mode = mode
        self.in_row = 0
        self.stopped = False
        # the Shopify hosts asked so far in this run, and that count at the last trip: a host's number is the
        # difference, so the numbering starts at 1 after each trip
        self.seen = 0
        self.tripped_at = 0

    def ask(self, walk: HostWalk) -> bool:
        """At a Shopify host's first request: False when the stop skips it (apply only), else True. A numbered host's
        decision line comes before its host line."""
        self.seen += 1
        if not self.stopped:
            walk.throttle_decision = "ask"
            return True
        dry = self.mode != common.MODE_APPLY
        if (self.seen - self.tripped_at) % THROTTLE_STOP_SAMPLE_EVERY == 0:
            walk.throttle_decision = "sample"
            if dry:
                logger.info("%s throttle_stop would_sample host=%s", PREFIX, walk.host)
            else:
                logger.info("%s throttle_stop sample host=%s", PREFIX, walk.host)
            return True
        walk.throttle_decision = "skip"
        if dry:
            logger.info("%s throttle_stop would_skip host=%s", PREFIX, walk.host)
            return True
        return False

    def after(self, walk: HostWalk, asked: bool) -> None:
        """After a host's host and throttle lines: count, trip or lift. A host the stop did not ask, a skipped (in
        dry: a would_skip) host and a host that made no request change nothing."""
        decision = walk.throttle_decision
        if decision not in ("ask", "sample") or not asked:
            return
        refused = (walk.reason == "throttled" or walk.retry_refused) and walk.pages == 0
        if decision == "sample":
            if not refused:
                self.stopped = False
                self.in_row = 0
                logger.info("%s throttle_stop lifted host=%s", PREFIX, walk.host)
            return
        self.in_row = self.in_row + 1 if refused else 0
        if self.in_row >= THROTTLE_STOP_AFTER:
            self.stopped = True
            self.tripped_at = self.seen
            logger.info("%s throttle_stop tripped host=%s after=%d", PREFIX, walk.host, self.in_row)


def _throttle_stops(walk: HostWalk, fetcher: Any, url: str, now: Any) -> bool:
    """RDR-THROTTLE, at a Shopify host's first request ``url`` (called only while the run's ThrottleStop is on the
    walk): True when the stop skips the host (apply only): its reason is then throttle_stop, and it makes no
    request, waits nothing and writes nothing (no strict and no clean line either). The fetcher's own gate is
    asked first with that request's arguments (pure: no request, no wait): a host it refuses is never seen by the
    stop and ends with its own reason as before. Never raises: an error walks as before, and its line holds fixed
    words and the host only."""
    try:
        if common.url_gate(walk.row, url, now, require_tos=fetcher.require_tos) is not None:
            return False
        if walk.throttle_stop.ask(walk):
            return False
    except Exception:  # noqa: BLE001 - the throttle stop never ends or changes a walk
        walk.throttle_decision = ""
        logger.warning("%s throttle_stop failed host=%s", PREFIX, walk.host)
        return False
    walk.reason = THROTTLE_STOP_REASON
    walk.strict = False
    walk.clean_mode = common.MODE_OFF
    return True


def _throttle_after(stop: ThrottleStop, walk: HostWalk, asked: bool) -> None:
    """RDR-THROTTLE: the stop's count, trip or lift after a host's host and throttle lines; never raises."""
    try:
        stop.after(walk, asked)
    except Exception:  # noqa: BLE001 - the throttle stop never ends the run
        logger.warning("%s throttle_stop failed host=%s", PREFIX, walk.host)


class RetryOnce:
    """RDR-RETRY: the run's one fetcher, with one polite second ask per shop. _run builds it only while the unit's
    switch is not off, and every reader of the run then asks through it (a currency probe through once).
    When a shop answers 429 and names 1 to RETRY_WAIT_MAX seconds, that time is waited, the same request (address,
    gates, headers, usual pause, hops) is made once more, and its answer is the one the reader gets; a reader's own
    request budget does not count it. Every other answer is handed on untouched: a 429 that names no such time, whose
    body is a page, that is a challenge or that came after a redirect, any other status, a gate's or the validator's
    word, a second refusal of a shop in the run, and a wait that would take the run's waits past RETRY_RUN_MAX. Every
    429 leaves one line with the kind of its body (one that is waited for: after its second ask, so none when the run
    is stopped in between). Dry (a truthy switch) waits for nothing and asks nothing more."""

    def __init__(self, inner: Any, mode: str) -> None:
        self.inner = inner
        self.mode = mode
        self.shops: set = set()  # the address roots whose one second ask is used (dry: would be)
        self.refused: set = set()  # the row hosts that got a second ask, for the throttle stop
        self.waits = self.seconds = self.answered = self.run_full = 0

    @property
    def requests(self) -> int:
        return self.inner.requests

    @property
    def require_tos(self) -> bool:
        return self.inner.require_tos

    def _wait(self, url: str, host: Any, res: Any) -> int:
        """The seconds to wait before the one second ask, counted as used; 0: the answer stands as it is."""
        from app.services import robots_registry as rr

        shop = rr._origin_of(url)
        if res.status != 429 or res.refused is not None or res.url != url or host is None or shop in self.shops:
            return 0
        word = _retry_after_word(res.headers)
        seconds = int(word) if word.isdigit() else 0
        if not 1 <= seconds <= RETRY_WAIT_MAX or _body_word(res.body) == "html":
            return 0
        if rr._challenge(res.status, res.headers, res.body):
            return 0
        if self.seconds + seconds > RETRY_RUN_MAX:
            self.run_full += 1
            return 0
        self.shops.add(shop)
        self.waits += 1
        self.seconds += seconds
        return seconds

    @staticmethod
    def _unwaited(row: Any, res: Any) -> None:
        """One line for a 429 that is not waited for: its Retry-After word and the kind of its body, never a text."""
        if res.status != 429:
            return
        host = row.get("host") if isinstance(row, dict) else None
        named, body = _retry_after_word(res.headers), _body_word(res.body)
        logger.info("%s retry no_wait host=%s retry_after=%s body=%s", PREFIX, host, named, body)

    async def once(self, url: str, row: Any = None, now: Any = None, **kwargs: Any) -> Any:
        """A currency probe's request: never asked again, so a refused probe is passed over as before and leaves the
        shop's one second ask to a page."""
        res = await self.inner.get(url, row, now, **kwargs)
        self._unwaited(row, res)
        return res

    async def get(self, url: str, row: Any = None, now: Any = None, **kwargs: Any) -> Any:
        from app.services import robots_registry as rr

        res = await self.inner.get(url, row, now, **kwargs)
        host = row.get("host") if isinstance(row, dict) else None
        try:
            seconds = self._wait(url, host, res)
        except Exception:  # noqa: BLE001 - an answer that cannot be judged stands as it is
            seconds = 0
        if not seconds:
            self._unwaited(row, res)
            return res
        body = _body_word(res.body)
        if self.mode != common.MODE_APPLY:
            logger.info("%s retry would_wait host=%s seconds=%d body=%s", PREFIX, host, seconds, body)
            return res
        # never taken back: for the stop this shop stays refused, as its first answer was, until a page of it is read
        self.refused.add(host)
        # the fetcher's own injected sleep (asyncio.sleep in production), as seed_kb_brands_wikidata._pause waits
        await rr._maybe_await(self.inner._polite._sleep(seconds))
        res = await self.inner.get(url, row, now, **kwargs)
        outcome = _end_reason(res) or "answered"
        if outcome == "answered":
            self.answered += 1
        logger.info("%s retry host=%s seconds=%d body=%s outcome=%s status=%d", PREFIX, host, seconds, body, outcome,
                    res.status if isinstance(res.status, int) else 0)
        self._unwaited(row, res)
        return res


async def _check_meta(walk: HostWalk, fetcher: Any, origin: str, row_cur: str, now: Any,
                      delay: float) -> Optional[str]:
    """Strict mode: ONE read of the shop's ``/meta.json`` before page 1, under the
    gates, agent, hops and wait of every feed request. None when its currency
    equals the row's: ``walk.meta`` is then "ok", or "country_disagrees" (counted,
    never a stop) when its country is another than the row's. Else the reason
    that ends the host: the walker's own reason for a refused or failed read,
    ``meta_unreadable`` for an answer that names no ISO currency or no ISO-2
    country, ``currency_disagrees``. Never a second request of its own (RDR-RETRY's one
    second ask is the fetcher's)."""
    from app.services import price_service as ps

    res = await fetcher.get(origin + "/meta.json", walk.row, now, timeout=FEED_TIMEOUT, delay=delay)
    reason = _end_reason(res)
    if reason == "throttled":
        _note_refusal(walk, fetcher, res, "meta", 0)
    if reason == "throttled" and walk.throttle_on:
        _note_throttle(walk, res, "meta")
    if reason is not None:
        return reason
    data = _json(res.body)
    if not isinstance(data, dict):
        return "meta_unreadable"
    code = ps._resolve_iso_currency(data.get("currency"))
    raw = data.get("country")
    country = raw.strip().upper() if isinstance(raw, str) else ""
    if code is None or not _ISO2.fullmatch(country):
        return "meta_unreadable"
    if code != row_cur:
        return "currency_disagrees"
    walk.meta = "ok"
    if country != walk.row.get("country"):
        walk.meta = "country_disagrees"
        walk.bump("country_disagrees")
    return None


def _feed_url(mech: str, origin: str, page: int) -> str:
    if mech == "shopify":
        return "%s/products.json?limit=%d&page=%d" % (origin, SHOPIFY_PAGE, page)
    return "%s/wp-json/wc/store/products?per_page=%d&page=%d" % (origin, WOO_PAGE, page)


async def walk_host(walk: HostWalk, fetcher: Any, now: Any) -> None:
    """The host-level gates (reader, ToS, a known currency, a robots record),
    then at most FEED_WALKER_MAX_PAGES pages on the record's origin. With the
    strict switch ON a Shopify host also needs an ISO-2 row country and a
    ``/meta.json`` answer naming the row's currency before page 1, and every
    request to it waits the Shopify floor."""
    walk.clean_mode = clean_mode()
    mech = walk.entry.get("mechanism")
    walk.strict = mech == "shopify" and shopify_strict_enabled()
    walk.woo_attr = mech == "woo_store_json" and woo_brand_attr_enabled()
    walk.spell_mode = brand_spellings_mode() if walk.woo_attr else common.MODE_OFF
    extra = None if mech in READERS else _extra_reader(mech)
    if mech not in READERS and extra is None:
        walk.reason = "no_reader"
        return
    tos = walk.row.get("tos")
    if not isinstance(tos, dict) or tos.get("verdict") != "allowed":
        walk.reason = "tos"
        return
    row_cur = common.row_currency(walk.row)
    if row_cur is None:
        walk.reason = "currency_unknown"
        return
    robots = walk.row.get("robots")
    origin = robots.get("origin") if isinstance(robots, dict) else None
    if not isinstance(origin, str) or not origin:
        walk.reason = "no_record"
        return
    if extra is not None:
        reader, reader_mode = extra
        await reader.walk(walk, fetcher, now, origin, row_cur, sys.modules[__name__])
        if reader_mode == common.MODE_DRY:
            walk.counts["dry_products"] = len(walk.product_rows)
            walk.counts["dry_variants"] = len(walk.variant_rows)
            walk.counts["dry_offers"] = len(walk.offer_rows)
            walk.drop_rows()
            walk.pids.clear()
        return
    delay = None
    if walk.strict:
        country = walk.row.get("country")
        if not isinstance(country, str) or not _ISO2.fullmatch(country):
            walk.reason = "country_unknown"
            return
        if walk.throttle_stop is not None and _throttle_stops(walk, fetcher, origin + "/meta.json", now):
            return
        delay = _shopify_delay(walk.row)
        meta = await _check_meta(walk, fetcher, origin, row_cur, now, delay)
        if meta is not None:
            walk.meta = walk.reason = meta
            return
    if (walk.throttle_stop is not None and mech == "shopify" and not walk.strict
            and _throttle_stops(walk, fetcher, _feed_url(mech, origin, 1), now)):
        return
    page_size = SHOPIFY_PAGE if mech == "shopify" else WOO_PAGE
    probed = mech != "shopify" or walk.strict
    for page in range(1, max_pages() + 1):
        res = await fetcher.get(_feed_url(mech, origin, page), walk.row, now, timeout=FEED_TIMEOUT,
                                delay=delay)
        reason = _end_reason(res)
        if reason == "throttled":
            _note_refusal(walk, fetcher, res, "feed", page)
        if reason == "throttled" and walk.throttle_on:
            _note_throttle(walk, res, "feed")
        if reason is not None:
            walk.reason = reason
            if walk.keep_on:
                walk.cut = _cut_short(walk, res, _feed_url(mech, origin, page))
            if walk.list_end_on:
                _note_list_end(walk, res, _feed_url(mech, origin, page))
            return
        data = _json(res.body)
        items = data.get("products") if (mech == "shopify" and isinstance(data, dict)) else data
        if not isinstance(items, list):
            walk.reason = "bad_feed"
            if walk.list_end_on:
                _note_list_end(walk, res, _feed_url(mech, origin, page))
            return
        walk.pages += 1
        observed = common._now()
        if not probed:
            probed = True
            handles = [p.get("handle") for p in items if isinstance(p, dict) and isinstance(p.get("handle"), str)]
            if not await _probe_currency(walk, fetcher, origin, handles, row_cur, now):
                walk.reason = "currency_disagrees"
                walk.drop_rows()
                return
        for product in items:
            if mech == "shopify":
                map_shopify(walk, origin, product, row_cur, observed)
            else:
                map_woo(walk, product, row_cur, observed)
        if len(items) < page_size:
            walk.rules.fill_codes(walk.variant_rows)
            return
    # RDR-WHY: every page up to FEED_WALKER_MAX_PAGES was full, so the walk stopped at the cap; the host stays
    # ok, its rows are written as before, and only the host line says so.
    walk.page_cap = 1


def _parse_args(argv: Optional[List[str]]) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="cron_feed_walker")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--report", default=None)
    return p.parse_args(argv if argv is not None else [])


def _write_host(writer: Any, walk: HostWalk) -> bool:
    """Whether the host's rows were written."""
    try:
        writer.products(list(walk.product_rows.values()))
        writer.variants(list(walk.variant_rows.values()))
        writer.offers(walk.offer_rows)
    except Exception as exc:  # noqa: BLE001 - one host's write never ends the run
        logger.warning("%s host=%s write failed (%s)", PREFIX, walk.host, type(exc).__name__)
        return False
    return True


def title_house_hosts() -> FrozenSet[str]:
    """CK2b-P2-5: the hosts of TITLE_HOUSES_FILE, whose listings name their house at the end of the title. A fault is
    never swallowed. Called only while a filing switch is not off."""
    from pathlib import Path

    data = json.loads((Path(__file__).resolve().parent.parent / TITLE_HOUSES_FILE).read_text(encoding="utf-8"))
    hosts = data["hosts"]
    if not isinstance(hosts, list) or not hosts or not all(
            isinstance(h, str) and h == h.strip().lower() and h for h in hosts):
        raise ValueError("hosts")
    return frozenset(hosts)


def _stored_products(client: Any) -> Tuple[List[Dict[str, Any]], int]:
    """CK2b-P2-5: every stored product with the shops that have an offer of it, and the number of products that the
    table itself gives, taken first."""
    table = common.KB_PRODUCTS_TABLE
    expected = client.table(table).select("id", count="exact").limit(1).execute().count
    if isinstance(expected, bool) or not isinstance(expected, int) or expected < 1:
        raise ValueError("count")
    rows: List[Dict[str, Any]] = []
    for page in range(common.MAX_PAGES):
        start = page * common.PAGE_SIZE
        data = (client.table(table).select(KEY_RULE_COLUMNS).order("id")
                .range(start, start + common.PAGE_SIZE - 1).execute().data)
        for r in data:
            hosts = {o["merchant_id"] for v in r[common.KB_VARIANTS_TABLE] for o in v[common.KB_OFFERS_TABLE]}
            rows.append({"id": r["id"], "brand": r["brand"], "name": r["name"], "hosts": hosts})
        if len(data) < common.PAGE_SIZE:
            break
    return rows, expected


def _key_rule(client: Any) -> Any:
    """CK2b-P2-5: the filing rule of this run (kb_key_join.KeyJoin), or None: both switches are off (then nothing is
    imported, read or logged), or the products could not be read in two tries (one WARNING, the run goes on as off).

    How a night that filed by the rule is undone: with both switches absent, or with ENABLE_KB_KEY_SPLIT at the
    counting word (the other switch never goes further than it), each shop's next reading that is written files every
    listing under today's id again, the one that its brand and title give without the rule. ENABLE_KB_KEY_JOIN alone
    at the counting word takes back only the moves of the word join_by_key. Nothing is deleted: a product with a mark
    stays, and its prices age. A shop whose reading fails, or is cut and not kept, waits for its next written
    reading."""
    split, join = common.run_mode(KEY_SPLIT_FLAG), common.run_mode(KEY_JOIN_FLAG)
    if split == common.MODE_OFF and join == common.MODE_OFF:
        return None
    fault = ""
    for _attempt in range(2):
        try:
            from app.services.kb_key_join import KeyJoin

            rows, expected = _stored_products(client)
            rule = KeyJoin(rows, expected, split=split, join=join, by_hosts=title_house_hosts())
            _leave_plain_out(rule, rows)  # no listing is filed by its key under one that leaves
        except Exception as exc:  # noqa: BLE001 - without the products the run files as before
            fault = type(exc).__name__
            continue
        logger.info("%s key_rule split=%s join=%s products=%d index_failed=0 at=%s", PREFIX, split, join,
                    rule.counts["products"], common.seen_utc(common._now()))
        return rule
    logger.warning("%s key_rule split=%s join=%s index_failed=1 (%s)", PREFIX, split, join, fault)
    return None


def _key_move_id(brand: Any, title: Any) -> Optional[str]:
    """CK2b-P2-5: the id that a title gives with this brand, by the call of _product. None where it gives none, and
    after a fault: that costs a line of the log this one id and nothing else."""
    try:
        return common.kb_leaf().kb_product_id(brand.strip(), title)
    except Exception:  # noqa: BLE001 - an id for the log never loses a line
        return None


async def _log_key_shop(rule: Any, walk: HostWalk, stored: Optional[bool], night: Dict[str, int]) -> None:
    """CK2b-P2-5: the end of one shop's walk; stored: its rows stand in the store (in a run that writes nothing: they
    would), None: some may, else the rule forgets the shop. One line with the products that the rule knew when the walk
    began, the time (what is stored until then is what the next walk meets) and the shop's counts: listings, as many as
    it judged, beside the reader's own kept, and "logged N of M" of its moves. Then those moves, each a line of JSON,
    for the job's private log only, in the rule's order and with a pause in front of every KEY_MOVE_BLOCK of every shop,
    the first too: other lines of the shop stand right before them.

    One night has two rooms (counted in night): KEY_MOVE_ROOM for the words of KEY_MOVE_ROOM_WORDS, KEY_MOVE_LINES for
    all others. A move whose room is full has no line, and the moves behind it go on. N is the lines of both rooms and
    M every move that the rule handed out, here and in the run's last line, so a cut by a room always shows. Once no
    half counts, the rule hands out ten moves of a shop for each word outside its SAMPLE_ALL; the word's own count
    holds them all.

    The two ids of an own_house line are made here. from_id is the id that the shop's brand gives. It does not say
    that the listing stood there: one that the copy mark refuses under that brand is not stored under it by that
    reading, and a brand that gives no id leaves it null. to_id is the id that the title's house gives, the first step
    alone. Where the rule files, a second move is one of its own, with the same title and address, and its from_id is
    this to_id; it has a line like any other move, unless it is cut. While the
    rule only counts, it is asked with the shop's own brand: a further line of the same title and address starts at
    the same from_id (it is the move under the shop's own brand), and the move that would follow under the title's
    house is not asked and has no line. A line can stand for a listing that was dropped afterwards.

    Two listings of one shop with one title and one address are one line; where a reader hands the rule no address,
    the title alone ties them. A shop whose write broke off (stored=None) has no line of a move: the rule hands none
    out."""
    known, before = rule.known, dict(rule.counts)
    moves = rule.shop_ended(stored)
    counts = " ".join("%s=%d" % (word, number - before[word]) for word, number in rule.counts.items()
                      if word not in ("products", "shops", "own_products"))
    used, logged = dict(night, moves=night["moves"] + len(moves)), []
    for move in moves:
        room, size = ("room", KEY_MOVE_ROOM) if move["word"] in KEY_MOVE_ROOM_WORDS else ("lines", KEY_MOVE_LINES)
        if used[room] < size:
            used[room] += 1
            logged.append(move)
    logger.info("%s key_shop host=%s stored=%s known=%d at=%s kept=%d %s logged %d of %d", PREFIX, walk.host,
                stored, known, common.seen_utc(common._now()), walk.kept, counts, len(logged), len(moves))
    night.update(used)
    for place, move in enumerate(logged, 1):
        if place % KEY_MOVE_BLOCK == 1:
            await asyncio.sleep(1)
        if move["word"] == "own_house":
            move = dict(move, from_id=_key_move_id(move["brand"], move["title"]),
                        to_id=_key_move_id(move["to_name"], move["title"]))
        line = json.dumps(move, ensure_ascii=False)
        logger.info("%s key_move host=%s %s", PREFIX, walk.host, line)


def _shown(rows: List[Dict[str, Any]]) -> Tuple[set, set]:
    """RDR-KEEP: the sizes that the stored price step can show from one shop's reading, by that step's own price test
    (one price over all rows of a size, and one over those in stock), and the sizes that it refuses because the reading
    holds them at two prices. It is never asked for a size without millilitres or strength ("|-" in the id). Of a price
    that comes twice in a reading the later row counts."""
    from app.services import stored_price_fallback as spf

    sizes: Dict[str, Dict[Tuple[str, float], Dict[str, Any]]] = {}
    for row in rows:
        offer = spf._parse_offer({**row, "amount": float(row["amount"])})  # tonight's rows hold it as text
        if offer["amount"] is not None and "|-" not in offer["variant_id"]:
            sizes.setdefault(offer["variant_id"], {})[offer["lvs"], offer["amount"]] = offer
    shown, doubled = set(), set()
    for name, size in sizes.items():
        whole = spf._collision(list(size.values()))[0]
        price = spf._collision([offer for offer in size.values() if offer["in_stock"] is True])[0]
        if whole is not None and price is not None:
            shown.add(name)
        if whole is None and len({offer["amount"] for offer in size.values()}) > 1:
            doubled.add(name)
    return shown, doubled


def _standing(client: Any, walk: HostWalk) -> Tuple[set, set]:
    """RDR-KEEP: the sizes of this shop that the app can still show if tonight writes nothing (_shown: of the shop's
    newest reading, the only one that the stored price step looks at), and those that stood at two prices when the
    shop's list last held them: pages that were kept since do not take that away. Both without what runs out within
    KEEP_SOON. Counts in walk.asks what it asks the store, and raises when the store does not answer as asked."""
    from app.services import stored_price_fallback as spf

    def offers(columns: str) -> Any:
        walk.asks += 1
        return client.table(common.KB_OFFERS_TABLE).select(columns).eq("merchant_id", walk.host)

    newest = offers("last_seen").order("last_seen", desc=True).limit(1).execute().data
    if newest == []:
        return set(), set()
    window = timedelta(seconds=spf.SV0_WALK_WINDOW_SECONDS)
    reading = common.seen_at(newest[0]["last_seen"]) - window
    days = spf.SV0_MAX_AGE_SECONDS // 86400
    start = common._now() + KEEP_SOON - timedelta(days=common.int_knob(KEEP_DAYS, days, days, 30))
    rows: List[Tuple[Any, Dict[str, Any]]] = []
    for _ in range(common.MAX_PAGES):
        page = (offers(spf.SV0_OFFER_COLUMNS).gte("last_seen", common.seen_utc(start)).order("id")
                .range(len(rows), len(rows) + common.PAGE_SIZE - 1).execute()).data
        rows.extend((common.seen_at(row["last_seen"]), row) for row in page)
        if len(page) < common.PAGE_SIZE:
            break
    last: Dict[str, Any] = {}  # per size: when the shop's list last held it
    for seen, row in rows:
        last[row["variant_id"]] = max(seen, last.get(row["variant_id"], seen))
    still = _shown([row for seen, row in rows if seen >= reading])[0]
    return still, _shown([row for seen, row in rows if seen >= last[row["variant_id"]] - window])[1]


def _askable(walk: HostWalk, sizes: set) -> set:
    """RDR-PLAIN, at apply: the sizes but those that the stored price step refuses for their name: too short for it
    (asked_core_short), as nearly every name of that rule, or with a second strength in it (asked_conc_ambiguous). A
    cut night neither gains nor loses them. A size that is not of that rule (feed_plain_names.ours) is not asked: it
    counts as without the switch. For the others, and for a name that ids of both rules have, the step's own word rules
    are asked for the name in the id, where "le parfum" stands as one word. In every other mode the sizes come back as
    they are."""
    if walk.plain_mode != common.MODE_APPLY:
        return sizes
    from app.services import price_service as ps
    from app.services import stored_price_fallback as spf
    from scripts import feed_plain_names

    alias = set().union(*spf._alias_groups(ps))

    def told(size: str) -> bool:
        house, name, strength = (size.split("|")[1:4] + ["", "", ""])[:3]
        name = name.partition("~")[0].replace("-", " ")
        # A name of the words that ids of both rules hold does not tell which one made it, unless the house stands with
        # a plus, as today's id alone writes it. Where nothing stands in front of a "~", there is no such name.
        both = "+" not in house and name.strip() != "" and feed_plain_names._IN_PHRASES.issuperset(name.split())
        if not both and not feed_plain_names.ours(house, size):
            return True
        name = name.replace("leparfum", " le parfum ")
        words = spf._core(ps, name, ()) - alias
        return spf._conc_labels(ps, name) <= {strength} and any(len(w) >= spf.SV0_MIN_FILTER_CHARS for w in words)

    return {size for size in sizes if told(size)}


def _keep_cut(client: Any, walk: HostWalk, mode: str, totals: Dict[str, int]) -> bool:
    """RDR-KEEP: whether tonight's pages of a cut shop are written: at apply, when the app can show more sizes from
    them than it still can without them. It shows a shop's newest reading only, so fewer would hide the rest. One line
    per cut shop, dry too: rows are the prices on its pages, holds the sizes that can be shown from them, asks the
    questions to the store; standing=-1: not asked (a proof, a no) or not answered. twice: the sizes that
    stand at two prices (_standing) while tonight's pages hold only one of the two, sold out or not. The app shows
    none of those, and holds leaves them out. While there is one, nothing is written: the app would show that one
    price, now or after another cut night, right or wrong."""
    holds = standing = -1
    twice = 0
    try:
        tonight, both = (_askable(walk, sizes) for sizes in _shown(walk.offer_rows))
        holds = len(tonight)
        if walk.cut not in ("check", "denied"):
            still, doubled = (_askable(walk, sizes) for sizes in _standing(client, walk))
            half = doubled.intersection(row["variant_id"] for row in walk.offer_rows) - both
            standing, twice, holds = len(still), len(half), len(tonight - doubled)
    except Exception as exc:  # noqa: BLE001 - what cannot be counted leaves the night as it was
        logger.warning("%s keep_cut_unread host=%s (%s)", PREFIX, walk.host, type(exc).__name__)
    gain = 0 <= standing < holds and not twice
    logger.info("%s keep_cut host=%s end=%s pages=%d rows=%d holds=%d twice=%d standing=%d gain=%d asks=%d", PREFIX,
                walk.host, walk.cut, walk.pages, len(walk.offer_rows), holds, twice, standing, gain, walk.asks)
    common.bump(totals, "hosts")
    common.bump(totals, "gain", int(gain))
    common.bump(totals, "holds", holds if gain else 0)
    return gain and mode == common.MODE_APPLY


def _drop_counts(walk: HostWalk) -> List[int]:
    """RDR-WHY: the fourteen integers of DROP_LOG_KEYS for the host line, in that order: the Salla and Zid
    counts of one name summed, refused_by_builder split into the product rows refused (refused_product) and the
    variant and offer rows refused (refused_row), page_cap as the page loop set it, and every other field the
    count of its own name. Integers only, never a product text."""
    counts = walk.counts
    own = {
        "no_jsonld": counts.get("salla_no_jsonld", 0) + counts.get("zid_no_jsonld", 0),
        "multi_offer": counts.get("salla_multi_offer", 0) + counts.get("zid_multi_offer", 0),
        "refused_product": walk.refused_products,
        "price_disagrees": counts.get("salla_price_disagrees", 0),
        "refused_row": counts.get("refused_by_builder", 0) - walk.refused_products,
        "page_cap": walk.page_cap,
    }
    return [own[key] if key in own else counts.get(key, 0) for key in DROP_LOG_KEYS]


async def _run(args: argparse.Namespace, mode: str, client: Any) -> int:
    try:
        rows = common.read_merchant_rows(client)
    except Exception as exc:  # noqa: BLE001
        logger.warning("%s kb_merchants read failed (%s)", PREFIX, type(exc).__name__)
        return 0
    now = common._now()
    fetcher = common.PoliteFetcher(require_tos=True)
    writer = common.KbWriter(client)
    kind_requests: Dict[str, int] = {}  # RDR-REFUSAL-NOTE: the requests that the run sent to the shops of each kind
    report: Dict[str, Any] = {"hosts": [], "ranking": []}
    carriers: Dict[str, set] = {}
    totals: Dict[str, int] = {}
    terms: Dict[str, List[Any]] = {}
    term_dry = False
    # RDR-THROTTLE: the throttle stop's switch, read once per run; while it is off no hook of the unit runs and no
    # line of it is logged.
    stop_mode = throttle_stop_mode()
    stop = ThrottleStop(stop_mode) if stop_mode != common.MODE_OFF else None
    if stop is not None:
        logger.info("%s throttle_stop mode=%s after=%d", PREFIX, stop_mode, THROTTLE_STOP_AFTER)
    # RDR-RETRY: the one second ask's switch, read once per run; while it is off the run keeps its plain fetcher and
    # no line of the unit is logged.
    retry_mode = retry_once_mode()
    retry = RetryOnce(fetcher, retry_mode) if retry_mode != common.MODE_OFF else None
    if retry is not None:
        fetcher = retry
        logger.info("%s retry mode=%s wait_max=%d run_max=%d", PREFIX, retry_mode, RETRY_WAIT_MAX, RETRY_RUN_MAX)
    # RDR-KEEP: the kept cut's switch, read once per run; while it is off no hook of the unit runs and no line of
    # it is logged. The run's totals: the cut shops, those whose pages bring more than they hide, and their sizes.
    keep_mode = keep_cut_mode()
    keep_totals = {"hosts": 0, "gain": 0, "holds": 0}
    if keep_mode != common.MODE_OFF:
        logger.info("%s keep_cut mode=%s", PREFIX, keep_mode)
    # RDR-SMALL: the list end's switch, read once per run; while it is off no hook of the part runs.
    list_end_on = list_end_enabled()
    # CAT-1: the category counts' switch, read once per run; while it is off no hook of the unit runs and no line of
    # it is logged. The run's tables: each field summed over the hosts, and fold -> [drops, hosts].
    cat_on = category_count_enabled()
    cat_totals: Dict[str, int] = {}
    cat_kinds: Dict[str, List[int]] = {}
    # RDR-PERF: the perfume test's switch, read once per run; while it is off, or its list does not load (one
    # WARNING with the type name, then the run goes on as off), no hook of the unit runs and no other line of it is
    # logged. The run's totals: each field summed over the hosts.
    perf_mode = perfume_test_mode()
    perf_shops: Optional[PerfumeShops] = None
    perf_totals: Dict[str, int] = {}
    if perf_mode != common.MODE_OFF:
        try:
            perf_shops = perfume_shops()
        except Exception as exc:  # noqa: BLE001 - a list that does not load runs the walk as off
            logger.warning("%s perf_list_skipped (%s)", PREFIX, type(exc).__name__)
            perf_mode = common.MODE_OFF
        else:
            logger.info("%s perf_list mode=%s hosts=%d hosts_pinned=%d rules_off=%d rules_off_pinned=%d "
                        "exclude_words=%d exclude_words_pinned=%d", PREFIX, perf_mode, len(perf_shops.hosts),
                        PERFUME_SHOPS_HOSTS, len(perf_shops.rules_off), PERFUME_SHOPS_RULES_OFF,
                        len(perf_shops.exclude), PERFUME_SHOPS_EXCLUDE_WORDS)
    # RDR-PLAIN: the plain names' switch, read once per run; while it is off no hook of the unit runs but
    # _leave_plain_out and no line of it is logged. The run's totals: each field summed over the hosts.
    plain_mode = common.run_mode(PLAIN_NAMES_FLAG)
    plain_totals: Dict[str, int] = {}
    # RDR-NEG: the scent denial's switch, read once per run; while it is off, or its rules do not build (one WARNING
    # with the type name, then the run goes on as off), no hook of the unit runs and no other line of it is logged.
    # The run's totals: each field summed over the hosts, and the hosts with a turned product.
    neg_mode = scent_denial_mode()
    neg_rules: Optional[NegRules] = None
    neg_totals: Dict[str, int] = {}
    neg_hosts = 0
    if neg_mode != common.MODE_OFF:
        try:
            neg_rules = _neg_rules()
        except Exception as exc:  # noqa: BLE001 - rules that do not build run the walk as off
            logger.warning("%s neg_rules_skipped (%s)", PREFIX, type(exc).__name__)
            neg_mode = common.MODE_OFF
    # RDR-SMALL: the row rules' switches, read once per run; while all five are off no rule is asked and no line of the
    # unit is logged. The run's totals: the counts of the hosts whose rows stand.
    rule_modes = {rule: common.run_mode(flag) for rule, flag in feed_row_rules.FLAGS.items()}
    rules_on = any(value != common.MODE_OFF for value in rule_modes.values())
    rule_totals = dict.fromkeys(feed_row_rules.COUNTS, 0)
    if rules_on:
        logger.info("%s row_rules market=%s second_page=%s codes=%s size=%s option=%s", PREFIX, *rule_modes.values())
    option_texts = OPTION_TEXTS_RUN
    # RDR-COPY: the copy mark's mode, once per run; off: no rule built, no setting read, no line.
    copy_mode = copy_mark_mode()
    copy_rules: Any = None
    copy_hosts: Dict[str, Tuple[str, ...]] = {}
    copy_totals: Dict[str, int] = {}
    copy_marked = 0
    if copy_mode != common.MODE_OFF:
        copy_mode, copy_rules, copy_hosts = _copy_start(copy_mode)
    # RDR-TEXT: the text read's switch, read once per run; while it is off, or its module does not load (one WARNING
    # with the type name, then the run goes on as off), no hook of the unit runs and no other line of it is logged.
    text_mode = text_read_mode()
    text_class: Any = None
    text_total: Any = None
    if text_mode != common.MODE_OFF:
        try:
            from scripts.feed_text_read import HostTexts as text_class
            from scripts.feed_text_read import RunTexts

            text_total = RunTexts()
        except Exception as exc:  # noqa: BLE001 - a module that does not load runs the walk as off
            logger.warning("%s text_module_skipped (%s)", PREFIX, type(exc).__name__)
    # RDR-TEXT, the shops' own words: a setting that cannot be read, or a module that does not load, is one WARNING with
    # the type name, and the run goes on as if it were unset.
    shop_words: Dict[str, Any] = {}
    if os.environ.get(SHOP_WORDS_SETTING, "").strip():
        try:
            from scripts.feed_shop_words import start as start_words

            shop_words = start_words(os.environ[SHOP_WORDS_SETTING])
        except Exception as exc:  # noqa: BLE001 - lines for a hand check never end the run
            logger.warning("%s shop_words_setting_skipped (%s)", PREFIX, type(exc).__name__)
    # CK2b-P2-5: the filing switches, read once per run in _key_rule; while both are off, or the stored products could
    # not be read, no hook of the unit runs.
    key_rule = _key_rule(client)
    key_night = {"room": 0, "lines": 0, "moves": 0}
    for row, entry in select_hosts(rows):
        walk = HostWalk(row, entry)
        walk.key_rule = key_rule
        if list_end_on:
            walk.list_end_on = True
        if copy_mode != common.MODE_OFF:
            walk.copy_mode = copy_mode
            walk.copy_rules = copy_rules
            walk.copy_own = copy_hosts.get(str(walk.host).strip().lower())
        if cat_on:
            walk.cat_on = True
        if perf_mode != common.MODE_OFF:
            walk.perf_mode = perf_mode
            walk.perf_shops = perf_shops
        if neg_mode != common.MODE_OFF:
            walk.neg_mode = neg_mode
            walk.neg_rules = neg_rules
        walk.plain_mode = plain_mode
        walk.rules = feed_row_rules.RowRules(rule_modes)
        if text_total is not None and entry.get("mechanism") in READERS:
            walk.text = text_class(text_mode == common.MODE_DRY)
        walk.words = shop_words.pop(walk.host, None)
        if keep_mode != common.MODE_OFF:
            walk.keep_on = True
        if stop is not None:
            walk.throttle_on = True
            walk.throttle_stop = stop
            asked = fetcher.requests
        kind, sent = str(entry.get("mechanism")), fetcher.requests
        walk.run_before = (now, sent, kind_requests.get(kind, 0))
        try:
            await walk_host(walk, fetcher, now)
        except Exception as exc:  # noqa: BLE001 - one host never ends the run
            walk.reason = "error_" + type(exc).__name__
        common.bump(kind_requests, kind, fetcher.requests - sent)
        ok = walk.reason == "ok"
        # RDR-KEEP: at apply the pages of a cut shop may stand like those of a shop that was read to its end.
        stands = ok or (walk.cut != "" and _keep_cut(client, walk, keep_mode, keep_totals))
        # CK2b-P2-5: whether the shop's rows stand in the store now, those of a kept cut too. None: the write broke off,
        # so some of them may. Those of a further reader that only counts were dropped, so they do not. In a run that
        # writes nothing: whether the shop was read as one that is stored, a further reader too.
        stored: Optional[bool] = stands
        if mode == common.MODE_APPLY and stands:
            stored = _write_host(writer, walk) or None
            if "dry_products" in walk.counts:
                stored = False
        for pid in walk.pids if stands else ():
            carriers.setdefault(pid, set()).add(walk.host)
        if copy_mode == common.MODE_APPLY:
            # RDR-COPY, apply only: the host line with the copy count at its end.
            logger.info("%s host=%s reason=%s pages=%d products=%d kept=%d offers=%d no_brand=%d no_jsonld=%d "
                        "multi_offer=%d non_fragrance=%d counterfeit=%d accessory=%d variable_spread=%d "
                        "no_identity=%d refused_product=%d no_variant=%d no_price=%d price_disagrees=%d "
                        "off_host=%d refused_row=%d page_cap=%d copy=%d", PREFIX, walk.host, walk.reason, walk.pages,
                        walk.products, walk.kept, len(walk.offer_rows), walk.counts.get("no_brand", 0),
                        *_drop_counts(walk), walk.counts.get("copy", 0))
            common.bump(totals, "copy", walk.counts.get("copy", 0))
        else:
            logger.info("%s host=%s reason=%s pages=%d products=%d kept=%d offers=%d no_brand=%d no_jsonld=%d "
                        "multi_offer=%d non_fragrance=%d counterfeit=%d accessory=%d variable_spread=%d "
                        "no_identity=%d refused_product=%d no_variant=%d no_price=%d price_disagrees=%d "
                        "off_host=%d refused_row=%d page_cap=%d", PREFIX, walk.host, walk.reason, walk.pages,
                        walk.products, walk.kept, len(walk.offer_rows), walk.counts.get("no_brand", 0),
                        *_drop_counts(walk))
        if walk.list_end is not None:
            logger.info("%s list_end host=%s reason=%s status=%d body=%s moved=%d front_mark=%d", PREFIX, walk.host,
                        walk.reason, *walk.list_end)
        if copy_mode != common.MODE_OFF:
            try:
                values = _log_copy(walk, perf_mode)
                for key, value in zip(COPY_LOG_KEYS, values, strict=True):
                    common.bump(copy_totals, key, value)
                if walk.copy.get("copy", 0) > 0:
                    copy_marked += 1
            except Exception as exc:  # noqa: BLE001 - one host's copy lines never end the run
                logger.warning("%s copy_skipped host=%s (%s)", PREFIX, walk.host, type(exc).__name__)
        if cat_on:
            # CAT-1: the host's cat line, then its counts into the run's tables; a fault is one WARNING with its type
            # name and never ends the run.
            try:
                values = [walk.cat.get(key, 0) for key in CAT_LOG_KEYS]
                host_kinds = list(walk.cat_kinds.items())
                logger.info("%s cat host=%s dropped=%d makeup=%d makeup_multi=%d makeup_gtin=%d haircare=%d "
                            "haircare_multi=%d haircare_gtin=%d skincare=%d skincare_multi=%d skincare_gtin=%d "
                            "other=%d none=%d acc_makeup=%d acc_haircare=%d acc_skincare=%d error=%d", PREFIX,
                            walk.host, *values)
                for key, value in zip(CAT_LOG_KEYS, values):
                    common.bump(cat_totals, key, value)
                for fold, count in host_kinds:
                    seen = cat_kinds.setdefault(fold, [0, 0])
                    seen[0] += count
                    seen[1] += 1
            except Exception as exc:  # noqa: BLE001 - one host's category line never ends the run
                logger.warning("%s cat_skipped host=%s (%s)", PREFIX, walk.host, type(exc).__name__)
        if perf_mode != common.MODE_OFF:
            # RDR-PERF: the host's perf line, then (dry only) its samples in the order taken, then its counts into
            # the run's totals; a fault is one WARNING with its type name and never ends the run.
            try:
                values = [walk.perf.get(key, 0) for key in PERF_LOG_KEYS]
                logger.info("%s perf host=%s words=%d shop=%d no_size=%d excluded=%d other_category=%d ar_size=%d "
                            "error=%d", PREFIX, walk.host, *values)
                for rule, text in walk.perf_samples:
                    logger.info("%s perf_sample host=%s rule=%s title=%s", PREFIX, walk.host, rule, text)
                for key, value in zip(PERF_LOG_KEYS, values, strict=True):
                    common.bump(perf_totals, key, value)
            except Exception as exc:  # noqa: BLE001 - one host's perf lines never end the run
                logger.warning("%s perf_skipped host=%s (%s)", PREFIX, walk.host, type(exc).__name__)
        if neg_mode != common.MODE_OFF:
            # RDR-NEG: the host's counts into the run's totals (no line per host); a fault is one WARNING with its
            # type name and never ends the run.
            try:
                host_turned = sum(walk.neg.get(name, 0) for name, _forms in NEG_FAMILIES)
                for key, value in list(walk.neg.items()):
                    common.bump(neg_totals, key, value)
                if host_turned > 0:
                    neg_hosts += 1
            except Exception as exc:  # noqa: BLE001 - one host's neg counts never end the run
                logger.warning("%s neg_skipped (%s)", PREFIX, type(exc).__name__)
        if plain_mode != common.MODE_OFF:
            # RDR-PLAIN: the host's plain line, then the type name of the run's first fault of the rule (one WARNING a
            # run), then (dry only) the host's samples in the order taken, then its counts into the run's totals; a
            # fault here is one WARNING with its type name and never ends the run.
            try:
                values = [walk.plain.get(key, 0) for key in PLAIN_LOG_KEYS]
                logger.info("%s plain host=%s named=%d no_house=%d tail=%d gender_lost=%d nameless=%d goods=%d "
                            "not_bottle=%d two_genders=%d option=%d refused=%d error=%d", PREFIX, walk.host, *values)
                if walk.plain_fault and not plain_totals.get("error"):
                    logger.warning("%s plain_fault host=%s (%s)", PREFIX, walk.host, walk.plain_fault)
                for sample in walk.plain_samples:
                    logger.info("%s plain_sample host=%s kind=%s id=%s house=%s title=%s", PREFIX, walk.host,
                                *sample)
                for key, value in zip(PLAIN_LOG_KEYS, values, strict=True):
                    common.bump(plain_totals, key, value)
            except Exception as exc:  # noqa: BLE001 - one host's plain lines never end the run
                logger.warning("%s plain_skipped host=%s (%s)", PREFIX, walk.host, type(exc).__name__)
        if any(walk.rules.counts.values()):
            # RDR-SMALL: a line for a host with a count, then its counts into the run's totals.
            logger.info("%s row_rules host=%s reason=%s %s", PREFIX, walk.host, walk.reason,
                        feed_row_rules.counts_line(walk.rules.counts))
            for name, count in walk.rules.counts.items() if stands else ():
                common.bump(rule_totals, name, count)
        if walk.rules.odd:
            # OPTION-WORD: the host's texts of a counting night; a fault is one WARNING with its type name and
            # never ends the run.
            try:
                shown = walk.rules.shown(min(OPTION_TEXTS_HOST, option_texts))
                option_texts -= len(shown)
                logger.info("%s option_texts host=%s logged %d of %d", PREFIX, walk.host, len(shown),
                            len(walk.rules.odd))
                for (kind, text), options in shown:
                    logger.info("%s option_text host=%s options=%d kind=%s text=%s", PREFIX, walk.host, options, kind,
                                _perf_title(text))
            except Exception as exc:  # noqa: BLE001 - one host's option texts never end the run
                logger.warning("%s option_texts_skipped host=%s (%s)", PREFIX, walk.host, type(exc).__name__)
        if text_total is not None and walk.text is not None:
            # RDR-TEXT: the host's lines, its counts join the run's; a fault is one WARNING with its type name
            # and never ends the run.
            try:
                country = walk.row.get("country")
                for line in text_total.take(walk.text, walk.host, country, walk.reason, walk.pages):
                    logger.info("%s %s", PREFIX, line)
            except Exception as exc:  # noqa: BLE001 - one host's text lines never end the run
                logger.warning("%s text_skipped host=%s (%s)", PREFIX, walk.host, type(exc).__name__)
        if walk.words is not None:
            try:
                for line in walk.words.lines(walk.host, walk.reason, walk.pages):
                    logger.info("%s %s", PREFIX, line)
            except Exception as exc:  # noqa: BLE001 - one host's lines never end the run
                logger.warning("%s shop_words_skipped host=%s (%s)", PREFIX, walk.host, type(exc).__name__)
        if key_rule is not None:
            # CK2b-P2-5: the shop's counts and moves; a fault is one WARNING with its type name and never ends the run.
            try:
                await _log_key_shop(key_rule, walk, stored, key_night)
            except Exception as exc:  # noqa: BLE001 - one host's filing lines never end the run
                logger.warning("%s key_rule_skipped host=%s (%s)", PREFIX, walk.host, type(exc).__name__)
        if stop is not None:
            if walk.throttle_status is not None:
                logger.info("%s throttle host=%s status=%d retry_after=%s at=%s", PREFIX, walk.host,
                            walk.throttle_status, walk.throttle_retry, walk.throttle_at)
            walk.retry_refused = retry is not None and walk.host in retry.refused
            _throttle_after(stop, walk, fetcher.requests > asked)
        if walk.strict:
            logger.info("%s strict host=%s meta=%s size_collision=%d size_collision_variants=%d", PREFIX,
                        walk.host, walk.meta, walk.counts.get("size_collision", 0),
                        walk.counts.get("size_collision_variants", 0))
        if walk.woo_attr:
            logger.info("%s woo_brand_attr host=%s from_attr=%d wait=%d missing=%d ambiguous=%d "
                        "unresolved=%d conflict=%d", PREFIX, walk.host, walk.counts.get("brand_from_attr", 0),
                        walk.counts.get("brand_attr_wait", 0), walk.counts.get("brand_attr_missing", 0),
                        walk.counts.get("brand_attr_ambiguous", 0), walk.counts.get("brand_attr_unresolved", 0),
                        walk.counts.get("brand_attr_conflict", 0))
        if walk.spell_mode == common.MODE_APPLY:
            logger.info("%s wb2_spellings host=%s from_spelling=%d from_new_house=%d spelling_conflict=%d", PREFIX,
                        walk.host, walk.counts.get("brand_from_spelling", 0),
                        walk.counts.get("brand_from_new_house", 0), walk.counts.get("spelling_conflict", 0))
            if walk.spell_loaded is not None:
                logger.info("%s wb2_list host=%s loaded=%d pinned=%d", PREFIX, walk.host, walk.spell_loaded,
                            BRAND_SPELLINGS_ENTRIES)
            if walk.spell_refused is not None:
                logger.warning("%s wb2_spellings host=%s file refused (%s)", PREFIX, walk.host, walk.spell_refused)
        if walk.clean_mode != common.MODE_OFF:
            logger.info("%s clean host=%s title_changed=%d title_entity=%d title_entity_unknown=%d "
                        "title_entity_invalid=%d title_line_break=%d title_control=%d title_format=%d "
                        "title_space=%d title_nfc=%d title_entity_left=%d title_emptied=%d title_over_bound=%d "
                        "brand_changed=%d brand_entity=%d brand_entity_unknown=%d brand_entity_invalid=%d "
                        "brand_line_break=%d brand_control=%d brand_format=%d brand_space=%d brand_nfc=%d "
                        "brand_entity_left=%d brand_emptied=%d brand_over_bound=%d error=%d",
                        PREFIX, walk.host, *[walk.counts.get(k, 0) for k in CLEAN_LOG_KEYS])
        if walk.spell_mode == common.MODE_DRY:
            term_dry = True
            try:
                _add_terms(terms, walk)
            except Exception as exc:  # noqa: BLE001 - the term lines never end the run
                logger.warning("%s wb2_terms_skipped host=%s (%s)", PREFIX, walk.host, type(exc).__name__)
        common.bump(totals, walk.reason)
        report["hosts"].append({"host": walk.host, "reason": walk.reason, "pages": walk.pages,
                                "products": walk.products, "kept": walk.kept, "offers": len(walk.offer_rows),
                                "counts": dict(walk.counts), "notes": list(walk.notes),
                                "samples": walk.samples[:SAMPLE_PER_HOST]})
    ranking = sorted(((len(h), pid) for pid, h in carriers.items()), key=lambda t: (-t[0], t[1]))
    report["ranking"] = [{"pid": pid, "merchants": n} for n, pid in ranking[:RANK_TOP]]
    totals["juices"] = len(ranking)
    totals["multi_merchant"] = sum(1 for n, _ in ranking if n > 1)
    common.log_counts(PREFIX, totals)
    if key_rule is not None:
        key_counts = " ".join("%s=%d" % item for item in key_rule.counts.items())
        key_lines = key_night["room"] + key_night["lines"]
        logger.info("%s key_total %s logged %d of %d", PREFIX, key_counts, key_lines, key_night["moves"])
    if neg_mode != common.MODE_OFF:
        try:
            _log_neg(neg_mode, perf_mode, neg_hosts, neg_totals)
        except Exception as exc:  # noqa: BLE001 - the neg line never ends the run
            logger.warning("%s neg_lines_skipped (%s)", PREFIX, type(exc).__name__)
    if rules_on:
        logger.info("%s row_rules total %s", PREFIX, feed_row_rules.counts_line(rule_totals))
    if copy_mode != common.MODE_OFF:
        try:
            _log_copy_total(copy_mode, copy_marked, copy_totals)
        except Exception as exc:  # noqa: BLE001 - the copy line never ends the run
            logger.warning("%s copy_lines_skipped (%s)", PREFIX, type(exc).__name__)
    if term_dry:
        _log_terms(terms)
    if cat_on:
        try:
            _log_cat(cat_totals, cat_kinds)
        except Exception as exc:  # noqa: BLE001 - the category lines never end the run
            logger.warning("%s cat_lines_skipped (%s)", PREFIX, type(exc).__name__)
    if perf_mode != common.MODE_OFF:
        try:
            _log_perf(perf_totals)
        except Exception as exc:  # noqa: BLE001 - the perf lines never end the run
            logger.warning("%s perf_lines_skipped (%s)", PREFIX, type(exc).__name__)
    if text_total is not None:
        try:
            for line in text_total.end():
                logger.info("%s %s", PREFIX, line)
        except Exception as exc:  # noqa: BLE001 - the last text lines never end the run
            logger.warning("%s text_lines_skipped (%s)", PREFIX, type(exc).__name__)
    if shop_words:  # a host of the setting that no walk took: a wrong name, or a shop that is not read
        unwalked = ",".join(sorted(shop_words))[:400]
        logger.warning("%s shop_words_no_walk hosts=%s", PREFIX, unwalked)
    if keep_mode != common.MODE_OFF:
        logger.info("%s keep_cut_total hosts=%d gain=%d holds=%d", PREFIX, *keep_totals.values())
    if plain_mode != common.MODE_OFF:
        values = [plain_totals.get(key, 0) for key in PLAIN_LOG_KEYS]
        logger.info("%s plain_total named=%d no_house=%d tail=%d gender_lost=%d nameless=%d goods=%d "
                    "not_bottle=%d two_genders=%d option=%d refused=%d error=%d", PREFIX, *values)
    if retry is not None:
        logger.info("%s retry_total waits=%d seconds=%d answered=%d run_full=%d", PREFIX, retry.waits, retry.seconds,
                    retry.answered, retry.run_full)
    common.write_report(args.report, report)
    return 0


def main(argv: Optional[List[str]] = None, client: Any = None) -> int:
    mode = feed_walker_mode()
    if mode == common.MODE_OFF:
        logger.info("%s mode=off ENABLE_FEED_WALKER not set; skipping run", PREFIX)
        return 0
    args = _parse_args(argv)
    mode = common.cli_mode(mode, args.dry_run)
    logger.info("%s mode=%s", PREFIX, mode)
    client = common.resolve_client(client, PREFIX)
    if client is None:
        return 0
    return asyncio.run(_run(args, mode, client))


run = main

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    sys.exit(main(sys.argv[1:]))
