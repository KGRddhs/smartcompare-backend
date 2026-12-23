"""A read-only sample sheet: how often is the store's matching right?

Three steps, run by hand from the checkout's root:

    python -B -m scripts.kb_match_sample draw --seed S --out FILE [--n N] [--shop HOST]
    python -B -m scripts.kb_match_sample sheet --in FILE --out FILE
    python -B -m scripts.kb_match_sample sum --in FILE

``draw`` reads the store, draws N products by a seed (200 when --n is not given) and
writes one private file. ``sheet`` turns that file into one CSV sheet, which a person
marks by hand. ``sum`` reads the marked sheet and prints counts and rates. Only ``draw``
connects, and it only reads: this file holds no call that writes to the store. The
terminal shows numbers, fixed words and, on a failure, an error's type.

Both files hold stored names, shops and addresses. They stay private: keep them, the
marked sheet too, out of every git checkout and out of every folder that a cloud service
copies. An output path inside a git checkout is refused, and so is one with a device
prefix, a question mark or a colon after a name. A folder that a cloud service copies is
not noticed, and where you save the marked sheet is not checked.

Exit 0: done. Exit 2: refused or failed, with one line on standard error. A failure
during the writing may leave a part of a file behind; it is not removed. ``sheet`` and
``sum`` refuse a part that lacks any drawn value. Keep the private file until the sum is
done: a refused sheet names no row and can only be made again from that file.

THE DRAW.

- Run it while nothing writes to the store. Its reads are many requests, not one moment:
  an offer that changes between two of them can be missing. Two offers of one size,
  shop, market and currency are refused as store_moved.
- Every stored product that is not merged away can be drawn, also one with no offer. The
  precision comes from the JUDGED products, not from the drawn ones, and a product with
  no offer is judged for stored_twice only. So read products_no_offer before the first
  mark. When too few products have an offer, draw again with the same --seed and a
  larger --n (up to 2000) into a new file, until enough have one: while the store stands
  still, the products drawn before come first again. Marks cannot move to a second
  sheet.
- For a second measurement take another seed: the same seed draws nearly the same
  products again.
- With --shop only products with an offer at that shop can be drawn, and the file holds
  that shop's offers only. The possible twins still come from the whole product list.
  The rates then speak for that shop, never for the store. A sample of the whole store
  says little about one small shop.
- redirects_missing=1 says that the table of merged-away products was not there. The
  file's first line then holds a fixed sentence on it, and the sheet and the sum say
  redirects=missing: a product that is already merged away can be in the sample, and a
  pair that is already joined can count as stored twice.

THE PRIVATE FILE (other material may take the same form). UTF-8 with no byte order mark,
one JSON object a line, at most 100 MiB. Every object has exactly these keys:

- line 1: match_sample (1), material ("store" or "other"), seed, frame, asked (whole
  numbers, or all three null for other material that was not drawn), drawn (the number
  of lines that follow), scope ("all" or "shop"), redirects_note (null, or the fixed
  sentence that ``draw`` writes when the table of merged-away products was not there);
- each later line, one product: id, brand, name (text, 1 to 600 characters), line,
  concentration, audience (the same, or null), identity_confidence ("high", "medium" or
  "low"), twins (0 to 5 objects of id and name; null when no hint was computed, for
  other material only), sizes;
- a size: id, size_ml (1 to 9999 or null), offers;
- an offer: id, shop, market, currency, amount (a decimal number as text), price_kind
  ("list", "sale" or "unknown"), evidence_rung (text, 1 to 600 characters), size_ml,
  in_stock (true, false or null), last_seen (an ISO time with an offset), url (http or
  https).

In other material identity_confidence and evidence_rung may be null.

No id stands twice among the products, among the sizes or among the offers. Size and
offer ids are compared as ``sum`` reads them: a control character counts as a space,
apostrophes at the start do not count, and something must be left. A value that would
fill a cell of the sheet with more than 30000 characters is refused.

HOW TO MARK. y = right, n = wrong, ? = cannot tell, empty = not looked at.

- Sort the WHOLE sheet or nothing. Sorting some columns only moves the marks to other
  rows, and ``sum`` cannot see it.
- brand_right, line_right, size_right and price_right are facts of the LINK: mark them
  on EVERY row that has a link, against the page that this link opens. A row with no
  link takes none of the four. When a page is gone, mark ?.
- brand_right: y when the page shows a product of this brand.
- line_right: y when the page shows this very perfume: this brand, this name, this
  strength and this audience. Another strength, another audience, a pack, a set, a
  tester, a body product or a copy is n.
- wrong_kind: only where line_right is n, one word for what the page shows instead:
  strength, audience, pack, set, tester, copy or other (a body product and any other
  perfume are other). strength and audience mean this very name in another strength or
  for another audience, so the brand is right there.
- Where line_right is n, leave size_right and price_right empty: they are not asked.
- size_right: y when the page sells the stored size, size_ml, under this link; n when it
  sells other sizes only. offer_size_ml is what the offer said; it only helps. A row
  with a link and an empty size_ml takes no size mark; ``sum`` counts those rows itself.
- price_right: y when the page shows this amount for this perfume in this size now; n
  when it shows another amount. A price that moved since last_seen is n too. ? when the
  page shows no price.
- Two marks of one row that cannot both be true are refused as marks_contradict, and
  the refusal names the first such row and the two marks: brand_right n beside
  line_right y, beside price_right y or beside the kind strength or audience, and
  size_right n beside price_right y. Two rows are never compared, not even when they
  have the same link.
- stored_twice is a fact of the product: one mark on any of its rows, also on a row with
  no link. Look at possible_twins. y when one of them is the same product: put its id in
  twice_other_id. y also for a twin you know from elsewhere. n when none of them is the
  same product, or the cell is empty: empty means that none was hinted. ? when you
  cannot tell, or the cell says "not computed". Two different strengths (EDP and EDT)
  are two products.
- In note write the title, the size and the amount that you saw on the page: the marks
  leave no other trail. Before a rate is used, have 20 random rows marked a second time
  by someone who does not see the first marks.
- Finish a product before you go to the next one, from the top.

HOW TO READ THE SUM.

- The line to read for prices is price_offers: the share of judged offers whose price is
  right. It leaves out every link that is marked as another perfume's (none), so it does
  not say how often the match is right: read line_offers beside it, the share of judged
  links that show the very perfume. price_offers covers offers of every age, market and
  stock state, and it measures the size and the age of the price together.
- The line price asks something else. Its yes is a product ALL of whose links show the
  very perfume, in a stored size that has a size_ml, at the right price; its no is a
  product with a wrong price on any link. size_offers and size are read in the same
  way, for the size alone.
- A line with unit=offers counts offers. The same four lines ending in _high count only
  the offers of products whose identity_confidence is high. Their interval
  (range=wilson) is Wilson's at 95 percent with the product as the drawn unit: it
  reckons as if all offers of one product were right or wrong together. The rate leaves
  the open marks, ? and empty, out; if_open_no and if_open_yes show what they could make
  of it.
- A line with unit=products counts products. One no makes a product no (on twice one y
  makes it yes); without one, one open answer makes it open. It prints a rate only when
  no product is open. Otherwise rate is - and low and high are the worst and the best
  case of the open ones (range=open).
- An open mark holds back others on its row. A line marked y counts as open while
  brand_right is ? or empty; a size or price marked y or n while the line is open; a
  price marked y while size_right is ? or empty and size_ml is there.
- A product with a link that shows another perfume, or with a link under a size that has
  no size_ml, is never yes on the lines size and price: it is no, open or none. Under
  such a size a price marked y is none and one marked n is a no, so price_offers can be
  too low by those rows, never too high.
- none is outside every share.
- size_without_ml counts the rows with a link and an empty size_ml. size_without_link
  counts the stored sizes with no link: nobody judges them, and their product can still
  be yes on every line.

WHAT IS NOT SEEN.

- The sheet shows one offer for each size, shop, market and currency, the newest. A
  second page of the same shop under the same size is not shown and not counted.
- The offers of merged-away products are in no sample.
- A twin outside the hint is not seen: one whose house is written another way in the
  product id, one whose name shares fewer than two words (one is enough when one of the
  two names has a single word), as in another alphabet or another spelling, or the sixth
  or later. So the share of products stored twice can be higher than the line twice
  says. While marks are open its low is the low end.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import logging
import math
import os
import sys
import unicodedata
import urllib.parse
import warnings
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TAG = "[MATCH_SAMPLE]"
DIGITS = "0123456789"
HEX_DIGITS = "0123456789abcdef"
SEED_MAX = 2147483647
SAMPLE_MAX = 2000

# The reads.
PAGE = 500
FRAME_MAX = 1000000
BATCH_IDS = 100
BATCH_COST = 5000
MISSING_TABLE = ("42P01", "PGRST205")
ID_BOUNDS = {"product": 512, "size": 517}
POOL_COLUMNS = {"id": "product", "brand": "text", "name": "text"}
PRODUCT_COLUMNS = {
    "id": "product",
    "brand": "text",
    "line": "?text",
    "name": "text",
    "concentration": "?text",
    "audience": "?text",
    "identity_confidence": "confidence",
}
SIZE_COLUMNS = {"id": "size", "product_id": "product", "size_ml": "?size_ml"}
OFFER_COLUMNS = {
    "id": "word",
    "variant_id": "size",
    "merchant_id": "word",
    "market": "word",
    "amount": "number",
    "observed_currency": "word",
    "size_ml": "?size_ml",
    "list_vs_sale": "price_kind",
    "evidence_rung": "text",
    "in_stock": "?stock",
    "last_seen": "time",
    "canonical_url": "url",
}
# What one offer of the view stands for: no two of them share all four.
OFFER_PLACE = ("variant_id", "merchant_id", "market", "observed_currency")

# The hint.
TWINS_MAX = 5
SHARED_MIN = 2

# The private file.
FILE_BYTES = 100 * 1024 * 1024
TEXT_MAX = 600
AMOUNT_MAX = 20
HEAD_NUMBERS = ("seed", "frame", "asked")
HEAD_KEYS = ("match_sample", "material") + HEAD_NUMBERS
HEAD_KEYS += ("drawn", "scope", "redirects_note")
REDIRECTS_NOTE = (
    "The table of merged-away products was not read: a product that is already "
    "merged away can be in this sample, and a pair that is already joined can "
    "count as stored twice."
)
MAY_BE_UNKNOWN = ("identity_confidence", "evidence_rung")  # in other material only
PRODUCT_KEYS = tuple(PRODUCT_COLUMNS) + ("twins", "sizes")
SIZE_KEYS = ("id", "size_ml", "offers")
OFFER_KINDS = {
    "id": "word",
    "shop": "word",
    "market": "word",
    "currency": "word",
    "amount": "amount",
    "price_kind": "price_kind",
    "evidence_rung": "text",
    "size_ml": "?size_ml",
    "in_stock": "?stock",
    "last_seen": "time",
    "url": "url",
}

# The sheet.
SHEET_FORM = "match-sample-sheet-1"
SHEET_WORDS = {
    "seed": ("-",),
    "frame": ("-",),
    "asked": ("-",),
    "drawn": (),
    "rows": (),
    "scope": ("all", "shop"),
    "material": ("store", "other"),
    "redirects": ("read", "missing", "-"),
}
CELL_MAX = 30000
SHEET_NUMBERS = ("seed", "frame", "asked", "drawn", "rows")
DRAWN_COLUMNS = (
    "no",
    "product_id",
    "brand",
    "line",
    "name",
    "concentration",
    "audience",
    "identity_confidence",
    "size_id",
    "size_ml",
    "offer_id",
    "shop",
    "market",
    "price",
    "currency",
    "price_kind",
    "evidence_rung",
    "offer_size_ml",
    "in_stock",
    "last_seen",
    "link",
    "possible_twins",
)
MARK_COLUMNS = (
    "brand_right",
    "line_right",
    "wrong_kind",
    "size_right",
    "price_right",
    "stored_twice",
    "twice_other_id",
    "note",
)
COLUMNS = DRAWN_COLUMNS + MARK_COLUMNS
DRAWN = len(DRAWN_COLUMNS)
WIDTH = len(COLUMNS)
TEXT_COLUMNS = (
    "product_id",
    "brand",
    "line",
    "name",
    "concentration",
    "audience",
    "size_id",
    "offer_id",
    "shop",
    "market",
    "currency",
    "evidence_rung",
    "possible_twins",
)
CONFIDENCE, SIZE_ID, SIZE_ML, OFFER_ID = 7, 8, 9, 10
BRAND, LINE, KIND, SIZE, PRICE, TWICE, OTHER_ID = range(DRAWN, DRAWN + 7)
STOCK_WORDS = {True: "yes", False: "no", None: "unknown"}

# The sum.
MARKS = {"y": "yes", "n": "no", "?": "cannot", "": "empty"}
KINDS = ("strength", "audience", "pack", "set", "tester", "copy", "other")
FACTS = ("brand", "line", "size", "price")
# Two marks of one row that cannot both be true.
CONTRADICTIONS = (
    (BRAND, "n", LINE, "y"),
    (BRAND, "n", PRICE, "y"),
    (BRAND, "n", KIND, "strength"),
    (BRAND, "n", KIND, "audience"),
    (SIZE, "n", PRICE, "y"),
)
ANSWERS = ("yes", "no", "cannot", "empty", "none")
Z = 1.959963984540054


class _Stop(Exception):
    """A refusal: a fixed word, and a detail that names nothing of the data."""

    def __init__(self, word, detail=None, code=None):
        self.word = word
        self.detail = detail
        self.code = code


class _Parser(argparse.ArgumentParser):
    """The standard parser, but it raises: its own message repeats what was typed."""

    def error(self, message):
        raise _Stop("bad_argument")


# ----------------------------------------------------------------------------
# the arguments and the files
# ----------------------------------------------------------------------------


def _number(text):
    if not 1 <= len(text) <= 10 or any(char not in DIGITS for char in text):
        raise _Stop("bad_argument")
    return int(text)


def _host(text):
    host = text.strip().lower()
    if not host:
        raise _Stop("bad_argument")
    return host


def _arguments(argv):
    options = [word.partition("=")[0] for word in argv if word.startswith("--")]
    if len(set(options)) != len(options):
        raise _Stop("bad_argument")
    parser = _Parser(prog="match-sample", add_help=False, allow_abbrev=False)
    steps = parser.add_subparsers(dest="step", required=True)
    draw = steps.add_parser("draw", add_help=False, allow_abbrev=False)
    draw.add_argument("--seed", type=_number, required=True)
    draw.add_argument("--out", required=True)
    draw.add_argument("--n", type=_number, default=200)
    draw.add_argument("--shop", type=_host)
    sheet = steps.add_parser("sheet", add_help=False, allow_abbrev=False)
    sheet.add_argument("--in", dest="source", required=True)
    sheet.add_argument("--out", required=True)
    total = steps.add_parser("sum", add_help=False, allow_abbrev=False)
    total.add_argument("--in", dest="source", required=True)
    args = parser.parse_args(argv)
    if args.step == "draw":
        if args.seed > SEED_MAX or not 1 <= args.n <= SAMPLE_MAX:
            raise _Stop("bad_argument")
    return args


def _out_path(text):
    """The resolved output path: outside every checkout, in a folder, and new."""
    # A device prefix, or a colon after a name, would slip past the tests below.
    device = "/".join(text.split("\\")).startswith("//./")
    if device or "?" in text or ":" in text[2:]:
        raise _Stop("bad_argument")
    path = Path(text).resolve()
    if path == ROOT or ROOT in path.parents:
        raise _Stop("out_in_checkout")
    if any(os.path.lexists(folder / ".git") for folder in path.parents):
        raise _Stop("out_in_checkout")
    if not path.parent.is_dir():
        raise _Stop("out_folder_missing")
    if os.path.lexists(path):
        raise _Stop("out_exists")
    return path


def _write_file(path, data):
    try:
        with open(path, "xb") as handle:
            handle.write(data)
    except OSError:
        raise _Stop("out_write_failed") from None


def _read_file(path, bound=None):
    """The file's bytes; a file over the bound counts as unreadable."""
    try:
        with open(path, "rb") as handle:
            data = handle.read(-1 if bound is None else bound + 1)
    except (OSError, ValueError):
        raise _Stop("file_unreadable") from None
    if bound is not None and len(data) > bound:
        raise _Stop("file_unreadable")
    return data


# ----------------------------------------------------------------------------
# the values
# ----------------------------------------------------------------------------


def _is_text(value):
    """Text of one character or more that UTF-8 can hold."""
    if not isinstance(value, str) or not value:
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _is_amount(text):
    """Digits and at most one point, above 0, 20 characters at most."""
    if len(text) > AMOUNT_MAX or any(char not in DIGITS + "." for char in text):
        return False
    return len(text.split(".")) <= 2 and any(char in "123456789" for char in text)


def _plain(value):
    return format(Decimal(str(value)).normalize(), "f")


def _stored_amount(value):
    """A stored amount as plain text, or None for one the column cannot hold."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        number = Decimal(str(value))
        if not number.is_finite() or not Decimal("0.001") <= number < 10**11:
            return None
    except (ArithmeticError, ValueError):
        return None
    text = _plain(value)
    return text if _is_amount(text) else None


def _utc(value):
    """An ISO time with an offset, turned to UTC, or None."""
    try:
        moment = datetime.fromisoformat(value)
        if moment.utcoffset() is None:
            return None
        return moment.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None


def _fits(kind, value):
    """Is this value of the kind? A kind that starts with ? may be null."""
    if kind.startswith("?"):
        if value is None:
            return True
        kind = kind[1:]
    if kind == "size_ml":
        return type(value) is int and 1 <= value <= 9999
    if kind == "stock":
        return isinstance(value, bool)
    if kind == "number":
        return _stored_amount(value) is not None
    if not _is_text(value):
        return False
    if kind == "text":
        return len(value) <= TEXT_MAX
    if kind == "amount":
        return _is_amount(value)
    if kind == "price_kind":
        return value in ("list", "sale", "unknown")
    if kind == "confidence":
        return value in ("high", "medium", "low")
    if kind == "time":
        return _utc(value) is not None
    if kind == "url":
        return value.startswith(("http://", "https://"))
    return True


# ----------------------------------------------------------------------------
# draw: the reads
# ----------------------------------------------------------------------------


def _house(client):
    """The client and the four relation names, the only things taken from the other
    scripts."""
    from scripts import cron_kb_coverage as coverage
    from scripts import kb_baseline as baseline
    from scripts import kb_seed_common as common

    made = common.resolve_client(client, TAG)
    products, sizes = common.KB_PRODUCTS_TABLE, common.KB_VARIANTS_TABLE
    latest = coverage.KB_OFFERS_LATEST_VIEW
    return made, products, sizes, latest, baseline.KB_PRODUCT_REDIRECTS_TABLE


def _batches(ids):
    """The ids in lists of at most 100. A list and the page key beside it stay within
    the bound, by their encoded length; one very long id can pass it alone."""
    batch, total, largest = [], 0, 0
    for one in ids:
        cost = len(urllib.parse.quote(one, safe="")) + 9
        most = max(largest, cost)
        full = len(batch) == BATCH_IDS or total + cost + most + 15 > BATCH_COST
        if batch and full:
            yield batch
            batch, total, most = [], 0, cost
        batch.append(one)
        total += cost
        largest = most
    if batch:
        yield batch


def _check_page(page, columns):
    """The page's form: a list, not too long, every field of its kind."""
    if not isinstance(page, list):
        raise _Stop("store_read_failed", "not_list")
    if len(page) > PAGE:
        raise _Stop("store_read_failed", "page_size")
    for row in page:
        if not isinstance(row, dict):
            raise _Stop("store_read_failed", "row_shape")
        for name, kind in columns.items():
            if name not in row or not _fits(kind, row[name]):
                raise _Stop("store_read_failed", "row_shape")
            if kind in ID_BOUNDS and len(row[name]) > ID_BOUNDS[kind]:
                raise _Stop("id_over_bound")


def _rows(client, table, columns, key, eq=None, ids=None):
    """Every row of one read, page by page; only an empty page ends it."""
    found, seen = [], set()
    for batch in [None] if ids is None else _batches(ids[1]):
        last = None
        while True:
            try:
                query = client.table(table).select(",".join(columns))
                if eq is not None:
                    query = query.eq(eq[0], eq[1])
                if batch is not None:
                    query = query.in_(ids[0], batch)
                if last is not None:
                    query = query.gt(key, last)
                answer = query.order(key).limit(PAGE).execute()
                page = getattr(answer, "data", None)
            except Exception as error:
                code = getattr(error, "code", None)
                name = type(error).__name__
                raise _Stop("store_read_failed", name, code) from None
            _check_page(page, columns)
            if not page:
                break
            for row in page:
                if row[key] in seen:
                    raise _Stop("store_read_failed", "key_order")
                seen.add(row[key])
                if batch is not None and row[ids[0]] not in batch:
                    raise _Stop("store_read_failed", "not_asked")
                found.append(row)
            if len(seen) > FRAME_MAX:
                raise _Stop("frame_over")
            last = page[-1][key]
    return found


def _products_at(client, sizes, latest, shop):
    """The ids of the products with an offer at this shop."""
    columns = {"id": "word", "variant_id": "size"}
    offers = _rows(client, latest, columns, "id", eq=("merchant_id", shop))
    wanted = sorted({offer["variant_id"] for offer in offers})
    columns = {"id": "size", "product_id": "product"}
    rows = _rows(client, sizes, columns, "id", ids=("id", wanted))
    return {row["product_id"] for row in rows}


def _rank(seed, pid):
    text = "match-sample-1\n" + str(seed) + "\n" + pid
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _read_store(args, client):
    """The drawn products in the file's form, and the numbers of the one line."""
    client, products, sizes, latest, redirects = _house(client)
    if client is None:
        raise _Stop("no_client")
    missing = 0
    try:
        columns = {"from_product_id": "product"}
        merged = _rows(client, redirects, columns, "from_product_id")
    except _Stop as stop:
        if stop.code not in MISSING_TABLE:
            raise
        merged, missing = [], 1
    losers = {row["from_product_id"] for row in merged}
    pool = _rows(client, products, POOL_COLUMNS, "id")
    pool = [row for row in pool if row["id"] not in losers]
    frame = [row["id"] for row in pool]
    if args.shop is not None:
        there = _products_at(client, sizes, latest, args.shop)
        frame = [pid for pid in frame if pid in there]
    if not frame:
        raise _Stop("frame_empty")
    drawn = sorted(frame, key=lambda pid: (_rank(args.seed, pid), pid))[: args.n]

    fields = {}
    for row in _rows(client, products, PRODUCT_COLUMNS, "id", ids=("id", drawn)):
        fields[row["id"]] = row
    if any(pid not in fields for pid in drawn):
        raise _Stop("store_moved")
    sizes_of, size_ids = {}, []
    for row in _rows(client, sizes, SIZE_COLUMNS, "id", ids=("product_id", drawn)):
        sizes_of.setdefault(row["product_id"], []).append(row)
        size_ids.append(row["id"])
    offers_of, places = {}, set()
    narrow = None if args.shop is None else ("merchant_id", args.shop)
    asked = ("variant_id", size_ids)
    for row in _rows(client, latest, OFFER_COLUMNS, "id", narrow, asked):
        place = tuple(row[name] for name in OFFER_PLACE)
        if place in places:
            raise _Stop("store_moved")
        places.add(place)
        offers_of.setdefault(row["variant_id"], []).append(_offer(row))

    twins = _hints(pool, drawn)
    sample = []
    for pid in drawn:
        product = {name: fields[pid][name] for name in PRODUCT_COLUMNS}
        product["twins"] = twins[pid]
        product["sizes"] = _sizes(sizes_of.get(pid, []), offers_of)
        sample.append(product)
    with_offer = [p for p in sample if any(size["offers"] for size in p["sizes"])]
    numbers = {
        "seed": args.seed,
        "asked": args.n,
        "frame": len(frame),
        "losers": len(merged),
        "redirects_missing": missing,
        "scope": "all" if args.shop is None else "shop",
        "drawn": len(sample),
        "sizes": len(size_ids),
        "offers": len(places),
        "products_no_size": len([p for p in sample if not p["sizes"]]),
        "products_no_offer": len(sample) - len(with_offer),
        "products_with_hint": len([p for p in sample if p["twins"]]),
    }
    return sample, numbers


# ----------------------------------------------------------------------------
# draw: the hint, the file
# ----------------------------------------------------------------------------


def _words(text):
    """The words of a text, in order: letters, digits and marks, case folded."""
    plain = unicodedata.normalize("NFKC", text).casefold()
    kept = [char if unicodedata.category(char)[0] in "LNM" else " " for char in plain]
    return "".join(kept).split()


def _house_key(row):
    """The house: the second part of the product id, or the brand's words when the id
    has none."""
    part = row["id"].partition("|")[2].partition("|")[0].strip()
    if part:
        return "id", part
    return "brand", " ".join(_words(row["brand"])) or row["brand"]


def _hints(pool, drawn):
    """Up to five possible twins for each drawn product, from the whole pool."""
    wanted = set(drawn)
    houses = {_house_key(row): [] for row in pool if row["id"] in wanted}
    for row in pool:
        key = _house_key(row)
        if key in houses:
            member = (row["id"], row["name"], set(_words(row["name"])))
            houses[key].append(member)
    twins = {}
    for members in houses.values():
        names = {}
        for _, _, words in members:
            for word in words:
                names[word] = names.get(word, 0) + 1
        for pid, _, words in members:
            if pid not in wanted:
                continue
            found = []
            for other, name, theirs in members:
                shared = words & theirs
                need = 1 if 1 in (len(words), len(theirs)) else SHARED_MIN
                if other != pid and len(shared) >= need:
                    rarest = min(names[word] for word in shared)
                    found.append((rarest, -len(shared), other, name))
            best = sorted(found)[:TWINS_MAX]
            twins[pid] = [{"id": one[2], "name": one[3]} for one in best]
    return twins


def _offer(row):
    """One stored offer in the file's form."""
    return {
        "id": row["id"],
        "shop": row["merchant_id"],
        "market": row["market"],
        "currency": row["observed_currency"],
        "amount": _stored_amount(row["amount"]),
        "price_kind": row["list_vs_sale"],
        "evidence_rung": row["evidence_rung"],
        "size_ml": row["size_ml"],
        "in_stock": row["in_stock"],
        "last_seen": _utc(row["last_seen"]).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "url": row["canonical_url"],
    }


def _offer_order(offer):
    return offer["shop"], offer["market"], offer["currency"], offer["id"]


def _size_order(row):
    return row["size_ml"] is not None, row["size_ml"] or 0, row["id"]


def _sizes(rows, offers_of):
    """One product's sizes in the file's form and order."""
    made = []
    for row in sorted(rows, key=_size_order):
        offers = sorted(offers_of.get(row["id"], []), key=_offer_order)
        made.append({"id": row["id"], "size_ml": row["size_ml"], "offers": offers})
    return made


def _compact(value):
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"))


def _draw(args, client):
    path = _out_path(args.out)
    # Keep the terminal to this script's own lines.
    level = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            sample, numbers = _read_store(args, client)
    finally:
        logging.disable(level)
    head = {
        "match_sample": 1,
        "material": "store",
        "seed": numbers["seed"],
        "frame": numbers["frame"],
        "asked": numbers["asked"],
        "drawn": numbers["drawn"],
        "scope": numbers["scope"],
        "redirects_note": REDIRECTS_NOTE if numbers["redirects_missing"] else None,
    }
    lines = [_compact(item) + "\n" for item in [head] + sample]
    _write_file(path, "".join(lines).encode("ascii"))
    pairs = ["%s=%s" % pair for pair in numbers.items()]
    return "%s draw %s" % (TAG, " ".join(pairs))


# ----------------------------------------------------------------------------
# sheet: the private file is read and tested
# ----------------------------------------------------------------------------


def _need(fine):
    if not fine:
        raise ValueError


def _need_keys(item, names):
    _need(isinstance(item, dict) and set(item) == set(names))


def _need_new(text, seen):
    _need(text not in seen)
    seen.add(text)


def _need_new_id(column, value, seen):
    """A size or offer id, tested in the form that ``sum`` will read in the sheet."""
    text = _cell(column, value).lstrip("'")
    _need(text)
    _need_new(text, seen)


def _no_doubles(pairs):
    """A JSON object as a dict; a key given twice is refused."""
    made = dict(pairs)
    _need(len(made) == len(pairs))
    return made


def _check_head(head):
    _need_keys(head, HEAD_KEYS)
    _need(type(head["match_sample"]) is int and head["match_sample"] == 1)
    _need(head["material"] in ("store", "other"))
    _need(head["scope"] in ("all", "shop"))
    _need(head["redirects_note"] in (None, REDIRECTS_NOTE))
    _need(type(head["drawn"]) is int and head["drawn"] >= 1)
    numbers = [head[name] for name in HEAD_NUMBERS]
    if head["material"] == "store" or any(one is not None for one in numbers):
        _need(all(type(one) is int for one in numbers))
        _need(numbers[0] >= 0 and numbers[1] >= 1 and numbers[2] >= 1)
    if head["material"] == "store":
        _need(head["drawn"] <= min(numbers[1], numbers[2]))


def _check_twins(twins, pid):
    _need(isinstance(twins, list) and len(twins) <= TWINS_MAX)
    seen = {pid}
    for twin in twins:
        _need_keys(twin, ("id", "name"))
        _need(_fits("text", twin["id"]) and _fits("text", twin["name"]))
        _need_new(twin["id"], seen)


def _check_values(item, kinds, material):
    for name, kind in kinds.items():
        unknown = item[name] is None and name in MAY_BE_UNKNOWN
        _need((unknown and material == "other") or _fits(kind, item[name]))


def _check_product(product, material, seen):
    """One product line; ``seen`` holds the ids of the lines before it."""
    _need_keys(product, PRODUCT_KEYS)
    _check_values(product, dict(PRODUCT_COLUMNS, id="text"), material)
    _need_new(product["id"], seen["products"])
    if product["twins"] is not None or material == "store":
        _check_twins(product["twins"], product["id"])
    _need(isinstance(product["sizes"], list))
    for size in product["sizes"]:
        _need_keys(size, SIZE_KEYS)
        _need(_fits("text", size["id"]) and _fits("?size_ml", size["size_ml"]))
        _need_new_id("size_id", size["id"], seen["sizes"])
        _need(isinstance(size["offers"], list))
        for offer in size["offers"]:
            _need_keys(offer, OFFER_KINDS)
            _check_values(offer, OFFER_KINDS, material)
            _need_new_id("offer_id", offer["id"], seen["offers"])


def _read_private(path):
    """The head and the products of a private file, every rule of its form tested."""
    try:
        lines = _read_file(path, FILE_BYTES).decode("utf-8").split("\n")
    except UnicodeDecodeError:
        raise _Stop("file_unreadable") from None
    if lines[-1] == "":
        lines = lines[:-1]
    head, products = None, []
    seen = {"products": set(), "sizes": set(), "offers": set()}
    for number, line in enumerate(lines, 1):
        try:
            item = json.loads(line, object_pairs_hook=_no_doubles)
            if head is None:
                _check_head(item)
                head = item
            else:
                _check_product(item, head["material"], seen)
                products.append(item)
        except (ValueError, RecursionError):
            raise _Stop("file_shape", "line %d" % number) from None
    if head is None:
        raise _Stop("file_shape", "line 1")
    if len(products) != head["drawn"]:
        # The first line that is missing, or the first one too many.
        first = min(len(products), head["drawn"]) + 2
        raise _Stop("file_shape", "line %d" % first)
    return head, products


# ----------------------------------------------------------------------------
# sheet: the rows, the digest
# ----------------------------------------------------------------------------


def _cell(column, value):
    """One drawn cell, safe from what a spreadsheet does to formulas and dates."""
    if value is None:
        return ""
    chars = [" " if unicodedata.category(c) == "Cc" else c for c in str(value)]
    text = "".join(chars)
    bare = text.strip()
    risky = bare.startswith(("=", "+", "-", "@"))
    if column in TEXT_COLUMNS and not risky:
        risky = any(char.isdigit() for char in text)
        risky = risky or bare.lower() in ("true", "false")
    return "'" + text if risky else text


def _offer_cells(offer):
    if offer is None:
        return [None] * 11
    return [
        offer["id"],
        offer["shop"],
        offer["market"],
        _plain(offer["amount"]),
        offer["currency"],
        offer["price_kind"],
        offer["evidence_rung"],
        offer["size_ml"],
        STOCK_WORDS[offer["in_stock"]],
        _utc(offer["last_seen"]).strftime("utc %Y-%m-%d %H:%M"),
        offer["url"],
    ]


def _sheet_rows(products):
    """One row for each product, size and offer, with empty cells for the marks."""
    rows = []
    for number, product in enumerate(products, 1):
        start = [number] + [product[name] for name in PRODUCT_COLUMNS]
        hint = "not computed"
        if product["twins"] is not None:
            twins = ["%s = %s" % (one["id"], one["name"]) for one in product["twins"]]
            hint = " ; ".join(twins)
        parts = []
        for size in product["sizes"]:
            for offer in size["offers"] or [None]:
                parts.append([size["id"], size["size_ml"]] + _offer_cells(offer))
        for part in parts or [[None, None] + _offer_cells(None)]:
            values = zip(DRAWN_COLUMNS, start + part + [hint])
            cells = [_cell(column, value) for column, value in values]
            rows.append(cells + [""] * len(MARK_COLUMNS))
    return rows


def _check_cells(rows):
    """The one bound on a drawn cell, for the step that writes it and the step that
    reads it."""
    if any(len(cell) > CELL_MAX for row in rows for cell in row[:DRAWN]):
        raise _Stop("cell_over_bound")


def _digest(head, rows):
    """The digest of the drawn cells, in any order of rows; leading apostrophes, which
    a spreadsheet may drop, do not count."""
    lines = [_compact([cell.lstrip("'") for cell in row[:DRAWN]]) for row in rows]
    text = "\n".join([head] + sorted(lines))
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def _sheet(args):
    path = _out_path(args.out)
    head, products = _read_private(args.source)
    rows = _sheet_rows(products)
    _check_cells(rows)
    read = "read" if head["material"] == "store" else None
    read = "missing" if head["redirects_note"] else read
    values = dict(head, rows=len(rows), redirects=read)
    words = [SHEET_FORM]
    for name in SHEET_WORDS:
        words.append("%s=%s" % (name, "-" if values[name] is None else values[name]))
    text = " ".join(words)
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(["#%s digest=%s" % (text, _digest(text, rows))])
    writer.writerow(COLUMNS)
    for row in rows:
        writer.writerow(row)
    _write_file(path, buffer.getvalue().encode("utf-8-sig"))
    return "%s sheet products=%d rows=%d" % (TAG, len(products), len(rows))


# ----------------------------------------------------------------------------
# sum: the marked sheet is read and tested
# ----------------------------------------------------------------------------


def _sheet_head(cell):
    """The text and the digest of the sheet's first cell."""
    text, _, digest = cell.partition(" digest=")
    words = text.split(" ")
    fine = words[0] == "#" + SHEET_FORM and len(words) == len(SHEET_WORDS) + 1
    fine = fine and len(digest) == 64 and all(char in HEX_DIGITS for char in digest)
    if not fine:
        raise _Stop("sheet_header")
    for name, word in zip(SHEET_WORDS, words[1:]):
        key, _, value = word.partition("=")
        number = value != "" and all(char in DIGITS for char in value)
        number = number and name in SHEET_NUMBERS
        if key != name or not (number or value in SHEET_WORDS[name]):
            raise _Stop("sheet_header")
    return " ".join([SHEET_FORM] + words[1:]), digest


def _read_sheet(path):
    """The head's text and the data rows, as (number in the file, cells) pairs."""
    try:
        text = _read_file(path).decode("utf-8-sig")
        table = list(csv.reader(io.StringIO(text, newline="")))
    except (UnicodeDecodeError, csv.Error):
        raise _Stop("file_unreadable") from None
    if len(table) < 2 or not table[0]:
        raise _Stop("sheet_header")
    head, digest = _sheet_head(table[0][0])
    if tuple(table[1][:WIDTH]) != COLUMNS or any(table[1][WIDTH:]):
        raise _Stop("sheet_header")
    rows = []
    for number, cells in enumerate(table[2:], 3):
        if any(cells[WIDTH:]):
            raise _Stop("sheet_shape", "row %d" % number)
        if any(cells):
            drawn = [cell.lstrip("'") for cell in cells[:DRAWN]]
            marks = cells[DRAWN:WIDTH] + [""] * (WIDTH - len(cells))
            rows.append((number, drawn + marks))
    _check_cells([cells for _, cells in rows])
    if _digest(head, [cells for _, cells in rows]) != digest:
        raise _Stop("sheet_changed")
    return head, rows


def _refuse_cells(word, numbers):
    if numbers:
        detail = "cells %d first row %d" % (len(numbers), min(numbers))
        raise _Stop(word, detail)


def _read_marks(rows):
    """The marks in small letters, put back in the rows. A wrong one is refused, and one
    that its row does not take: only a link is judged, and size and price only while the
    link is not marked as another perfume's. So are two that cannot both be true."""
    unknown, no_subject, clashes = [], [], []
    for number, cells in rows:
        for place in (BRAND, LINE, KIND, SIZE, PRICE, TWICE):
            cells[place] = cells[place].strip().lower()
            known = cells[place] in MARKS
            if place == KIND:
                known = cells[place] in ("",) + KINDS
            if not known:
                unknown.append(number)
        linked, wrong = cells[OFFER_ID] != "", cells[LINE] == "n"
        priced = linked and not wrong
        sized = priced and cells[SIZE_ML] != ""
        taken = ((BRAND, linked), (LINE, linked), (KIND, wrong))
        for place, fits in taken + ((SIZE, sized), (PRICE, priced)):
            if cells[place] and not fits:
                no_subject.append(number)
        for one, mark, other, word in CONTRADICTIONS:
            if cells[one] == mark and cells[other] == word:
                names = (COLUMNS[one], mark, COLUMNS[other], word)
                clashes.append((number, " ".join(names)))
    _refuse_cells("mark_unknown", unknown)
    _refuse_cells("mark_without_subject", no_subject)
    if clashes:
        detail = "pairs %d first row %d %s" % ((len(clashes),) + clashes[0])
        raise _Stop("marks_contradict", detail)


# ----------------------------------------------------------------------------
# sum: the answers, the rates
# ----------------------------------------------------------------------------


def _asked(mark, line, has_subject):
    """The size or the price of one link: none when it is not asked, and neither yes nor
    no while the link itself is open."""
    if line == "no" or not has_subject:
        return "none"
    answer = MARKS[mark]
    return line if answer in ("yes", "no") and line != "yes" else answer


def _judged(cells):
    """The four answers of one row with a link. A right line needs a right brand, and a
    right price a right size: none when the size has no size_ml."""
    brand, line = MARKS[cells[BRAND]], MARKS[cells[LINE]]
    line = brand if line == "yes" else line
    size = _asked(cells[SIZE], line, cells[SIZE_ML] != "")
    price = _asked(cells[PRICE], line, True)
    price = size if price == "yes" else price
    return {"brand": brand, "line": line, "size": size, "price": price}


def _over(answers):
    """One answer for a product, over its links: a yes only when every one is a yes."""
    if not answers:
        return "none"
    for answer in ("no", "cannot", "empty", "none"):
        if answer in answers:
            return answer
    return "yes"


def _twice(marks):
    """Stored twice: here the yes is the bad answer, so a single y is enough."""
    for mark, answer in (("y", "yes"), ("?", "cannot"), ("n", "no")):
        if mark in marks:
            return answer
    return "empty"


def _share(part, whole):
    return "%.1f" % (100 * part / whole) if whole else "-"


def _interval(share, size):
    """Wilson's interval at 95 percent, for a share seen on this many drawn units."""
    square = Z * Z
    scale = 1 + square / size
    middle = (share + square / (2 * size)) / scale
    spread = share * (1 - share) / size + square / (4 * size * size)
    half = Z / scale * math.sqrt(spread)
    low, high = max(0, middle - half), min(1, middle + half)
    return "%.1f" % (100 * low), "%.1f" % (100 * high)


def _units(groups):
    """How many drawn units the judged answers are worth when all answers of one group
    are right or wrong together."""
    sizes = [len([one for one in group if one in ("yes", "no")]) for group in groups]
    return sum(sizes) ** 2 / sum(size * size for size in sizes)


def _line(name, unit, groups):
    """One printed line; a group holds the answers of one drawn product."""
    counts = {answer: 0 for answer in ANSWERS}
    for group in groups:
        for answer in group:
            counts[answer] += 1
    yes, judged = counts["yes"], counts["yes"] + counts["no"]
    still_open = counts["cannot"] + counts["empty"]
    worst = _share(yes, judged + still_open)
    best = _share(yes + still_open, judged + still_open)
    rate, low, high, bounds = "-", "-", "-", "-"
    if unit == "products" and still_open:
        # An open mark takes right products away and leaves wrong ones: no plain rate.
        low, high, bounds = worst, best, "open"
    elif judged:
        rate, bounds = _share(yes, judged), "wilson"
        low, high = _interval(yes / judged, _units(groups))
    pairs = ["%s=%d" % pair for pair in counts.items()]
    pairs += ["rate=" + rate, "low=" + low, "high=" + high, "range=" + bounds]
    pairs += ["if_open_no=" + worst, "if_open_yes=" + best]
    return "%s %s unit=%s %s" % (TAG, name, unit, " ".join(pairs))


def _sum(args):
    head, rows = _read_sheet(args.source)
    _read_marks(rows)
    products = {}
    for _, cells in rows:
        products.setdefault(cells[0], []).append(cells)
    links, sure, twice = [], [], []
    without_id, without_ml, without_link = 0, 0, 0
    kinds = {kind: 0 for kind in KINDS + ("not_given",)}
    for mine in products.values():
        judged = [_judged(cells) for cells in mine if cells[OFFER_ID]]
        links.append(judged)
        if mine[0][CONFIDENCE] == "high":
            sure.append(judged)
        without_ml += len([c for c in mine if c[OFFER_ID] and not c[SIZE_ML]])
        without_link += len([c for c in mine if c[SIZE_ID] and not c[OFFER_ID]])
        for cells in mine:
            if cells[LINE] == "n":
                kinds[cells[KIND] or "not_given"] += 1
        answer = _twice([cells[TWICE] for cells in mine])
        twice.append([answer])
        named = [cells[OTHER_ID].strip() for cells in mine if cells[TWICE] == "y"]
        if answer == "yes" and not any(named):
            without_id += 1
    lines = ["%s sum %s" % (TAG, head.partition(" ")[2])]
    for name in FACTS:
        groups = [[_over([one[name] for one in judged])] for judged in links]
        lines.append(_line(name, "products", groups))
    for ending, some in (("_offers", links), ("_offers_high", sure)):
        for name in FACTS:
            groups = [[one[name] for one in judged] for judged in some]
            lines.append(_line(name + ending, "offers", groups))
    lines.append(_line("twice", "products", twice))
    pairs = ["%s=%d" % pair for pair in kinds.items()]
    lines.append("%s kinds %s" % (TAG, " ".join(pairs)))
    lines.append("%s size_without_ml=%d" % (TAG, without_ml))
    lines.append("%s size_without_link=%d" % (TAG, without_link))
    lines.append("%s twice_without_id=%d" % (TAG, without_id))
    return "\n".join(lines)


# ----------------------------------------------------------------------------
# the entry
# ----------------------------------------------------------------------------


def _run(argv, client):
    args = _arguments(argv)
    if args.step == "draw":
        return _draw(args, client)
    if args.step == "sheet":
        return _sheet(args)
    return _sum(args)


def main(argv, client=None):
    """Run one step: 0 when it is done, 2 for every refusal and every failure."""
    try:
        print(_run(argv, client))
        return 0
    except _Stop as stop:
        word, detail = stop.word, stop.detail
    except KeyboardInterrupt:
        word, detail = "interrupted", None
    except Exception as error:
        word, detail = "internal_error", type(error).__name__
    tail = "" if detail is None else " (%s)" % detail
    print("match sample: %s%s" % (word, tail), file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
