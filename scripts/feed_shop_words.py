"""RDR-TEXT, the shops' own words: what a shop's answer said about the products of a drawn sample.

A person who checks stored matches by hand needs the shop's own words beside the stored ones. For each shop that the
setting names, this module holds the products with the lowest ranks of the draw of scripts/kb_match_sample.py, and logs
what the feed said about their pages. It asks a shop for nothing and changes no row. The words are shown as the shop
sent them, prices too: the reader's own reading is what is checked.

It holds more products than a sheet of 50 needs, because the reader also files products that the sheet cannot draw (one
without a price, one that was merged away), and those take places. The head line names the last rank held, when places
ran out. So a drawn product with a lower rank and no line was not filed under its id that night: the shop did not send
it, or sent it with other words. Such a row is open, never right.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter, deque
from typing import Any, Deque, Dict, List, Tuple

from scripts.feed_text_read import RAW_CAP, one_line, plain_text

HELD = 100  # products of one shop
PAGES = 8  # pages shown of one product, the last ones; the others are counted
HOSTS = 10  # shops in the setting
SEED_MAX = 2147483647
TEXT, NEAR = (
    300,
    60,
)  # characters of a description: its beginning, and around a telling word after it
#: words that tell a strength, a size, for whom it is, and another kind of goods: the first of each is shown
_TELLS = tuple(
    re.compile(words, re.I)
    for words in (
        r"\b(?:edp|edt|edc|eau de|extrait|parfum|concentration)\b|\u0628\u0627\u0631\u0641|\u0628\u0631\u0641|\u062a\u0648\u0627\u0644\u064a\u062a|\u0627\u0643\u0633\u062a\u0631|\u062a\u0631\u0643\u064a\u0632",
        r"\d ?(?:ml|\u0645\u0644)\b",
        r"\b(?:men|women|man|woman|ladies|unisex|him|her)\b|\u0631\u062c\u0627\u0644|\u0646\u0633\u0627|\u0644\u0644\u062c\u0646\u0633\u064a\u0646",
        r"\b(?:testers?|sets?|refills?|hair|body|mist|oil|samples?|mini|deodorant)\b|\u062a\u0633\u062a\u0631|\u0637\u0642\u0645|\u0644\u0644\u0634\u0639\u0631|\u0644\u0644\u062c\u0633\u0645|\u0632\u064a\u062a",
    )
)


def rank(seed: int, pid: str) -> str:
    """The place of a product in the draw: the lowest ranks are drawn (the rank of scripts/kb_match_sample.py)."""
    return hashlib.sha256(
        ("match-sample-1\n%d\n%s" % (seed, pid)).encode("utf-8")
    ).hexdigest()


def start(setting: str) -> Dict[str, "ShopWords"]:
    """The setting "<seed>@<host>,<host>" as an empty ShopWords for each host; ValueError for any other text."""
    number, sign, names = setting.strip().partition("@")
    hosts = [name.strip().lower() for name in names.split(",")]
    if not (sign and number.isascii() and number.isdigit() and int(number) <= SEED_MAX):
        raise ValueError("seed")
    if "" in hosts or len(hosts) > HOSTS:
        raise ValueError("hosts")
    return {host: ShopWords(int(number)) for host in hosts}


def _entries(value: Any) -> List[Dict[str, Any]]:
    return (
        [entry for entry in value if isinstance(entry, dict)]
        if isinstance(value, list)
        else []
    )


def _texts(value: Any, name: str) -> str:
    return " / ".join(
        entry[name] for entry in _entries(value) if isinstance(entry.get(name), str)
    )


def _plain(value: Any, cut: int) -> str:
    return one_line(plain_text(value[:RAW_CAP]) if isinstance(value, str) else "", cut)


def _sent(value: Any) -> str:
    """A number as the shop sent it: 0 is a value, only a missing one is none. Of any other thing its kind."""
    plain = value is None or isinstance(value, (str, int, float))
    return one_line(
        ("" if value is None else str(value)[:200]) if plain else type(value).__name__,
        20,
    )


def _described(value: Any) -> str:
    """The beginning of a description, and a piece around the first telling word of each kind that stands after it."""
    whole = _plain(value, RAW_CAP)
    if len(whole) <= TEXT:
        return whole
    cut = whole.rfind(" ", 0, TEXT) + 1 or TEXT
    places = sorted(
        found.start() for found in (tell.search(whole, cut) for tell in _TELLS) if found
    )
    pieces, end = [whole[:cut].strip()], cut
    for place in places:
        if place + NEAR // 3 > end:  # not yet in the piece before
            begin = max(end, place - NEAR // 2)
            end = begin + NEAR
            pieces.append(whole[begin:end].strip())
    return " .. ".join(pieces)


def page_words(product: Dict[str, Any]) -> str:
    """One page of a shop as the WooCommerce feed sends it, on one line. The address stands last, whole."""
    prices = product.get("prices") if isinstance(product.get("prices"), dict) else {}
    between = (
        prices.get("price_range") if isinstance(prices.get("price_range"), dict) else {}
    )
    stock = product.get("is_in_stock")
    listed = "; ".join(
        "%s: %s" % (a.get("name"), _texts(a.get("terms"), "name"))
        for a in _entries(product.get("attributes"))
    )
    link = (
        product["permalink"][:2000] if isinstance(product.get("permalink"), str) else ""
    )
    fields = (
        ("name", _plain(product.get("name"), 200)),
        ("brand", _plain(_texts(product.get("brands"), "name"), 80)),
        ("shown", _plain(product.get("price_html"), 160)),
        ("price", _sent(prices.get("price"))),
        ("regular", _sent(prices.get("regular_price"))),
        ("sale", _sent(prices.get("sale_price"))),
        ("from", _sent(between.get("min_amount"))),
        ("to", _sent(between.get("max_amount"))),
        ("unit", _sent(prices.get("currency_minor_unit"))),
        ("cur", _sent(prices.get("currency_code"))),
        ("stock", "yes" if stock is True else "no" if stock is False else "-"),
        ("type", _plain(product.get("type"), 20)),
        ("kinds", _plain(_texts(product.get("categories"), "name"), 160)),
        ("tags", _plain(_texts(product.get("tags"), "name"), 160)),
        ("list", _plain(listed, 400)),
        ("text", _described(product.get("description"))),
        ("short", _plain(product.get("short_description"), 200)),
        (
            "at",
            "".join(ch for ch in link if ch.isprintable() and not ch.isspace())[:1000]
            or "-",
        ),
    )
    return " ".join("%s=%s" % field for field in fields)


class ShopWords:
    """The pages of one shop that landed on the products with the lowest ranks."""

    def __init__(self, seed: int) -> None:
        self.seed = seed
        self.held: Dict[Tuple[str, str], Deque[str]] = (
            {}
        )  # (rank, product id) -> its last pages
        self.pages: "Counter[Tuple[str, str]]" = Counter()
        self.full = False  # a product was left out, so the ranks held have an end
        self.errors = 0

    def take(self, pid: str, product: Dict[str, Any]) -> None:
        """One page that the reader has filed under ``pid``; a fault is counted and never reaches the walk."""
        try:
            place = (rank(self.seed, pid), pid)
            if place not in self.held:
                if len(self.held) == HELD:
                    self.full = True
                    last = max(self.held)
                    if place > last:
                        return
                    del self.held[last]
                self.held[place] = deque(maxlen=PAGES)
            self.pages[place] += 1
            self.held[place].append(page_words(product))
        except Exception:  # noqa: BLE001 - a line for a hand check never ends a walk
            self.errors += 1

    def lines(self, host: str, end: str, pages: int) -> List[str]:
        """The log lines of the shop. ``end`` is the reason of its walk: after any other than ok nothing was stored, or
        only what was read before the cut (the reader's keep_cut line tells)."""
        said = []
        for number, (place, held) in enumerate(sorted(self.held.items()), 1):
            pid = (
                place[1] if place[1].isprintable() else ascii(place[1])
            )  # a shop's words stand in it
            said += [
                "shop_words host=%s rank=%d pid=%s %s" % (host, number, pid, words)
                for words in held
            ]
        landed = sum(self.pages[place] for place in self.held)
        last = max(self.held)[0][:16] if self.full else "-"
        numbers = (
            host,
            end,
            pages,
            len(self.held),
            landed,
            len(said),
            self.errors,
            last,
        )
        return [
            "shop_words host=%s end=%s pages=%d products=%d landed=%d shown=%d error=%d last=%s"
            % numbers,
            *said,
        ]
