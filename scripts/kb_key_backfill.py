"""CK2b-P2 step P2-4: the key backfill, the only writer of the key table of migration 058.

The switch ENABLE_KB_KEY_ROWS is read per call, as the first statement of main, by the shared
run_mode: unset, blank, false, 0, no, off, the word dry and any other value are OFF (nothing is
read, nothing of the app is loaded, no client is made); true, 1, yes and on are DRY; the exact
word apply (any case, spaces stripped) is APPLY. The --dry-run option downgrades APPLY to DRY and
never upgrades OFF. Run by hand: python -m scripts.kb_key_backfill [--dry-run] [--held-out FILE]
[--reviewed FILE].

The work: every product row (id, brand, name) is read in pages ordered by id; its key row is
parse_listing(brand, name) of app/services/kb_store_key.py, then store_product_key and
store_key_prefix of that same result; the present rows of its key version are read once. DRY
writes nothing to the store.
APPLY inserts the missing rows (insert-ignore on product id and key version), never updates and
never deletes; a present row that differs is counted and skipped.

Held out: what may be a pack without saying so. "Ember 24 ml" at exactly twice the price of the
12 ml bottle has the key of the single bottle, for the key of a bottle holds no size and no price.
So the offers are read too. Where one shop sells two sizes under one key in one currency, and the
price of the larger one is a whole multiple of the smaller one's, twice or more, the missing row of
the larger one's product is not sent and is counted rows_held_out. The sizes need not fit: a true
large bottle at such a price waits too, until a person has read it. Every price in the table
counts, also an older one; a list price is not compared with a sale price.
--held-out writes each such pair of offers to a new file, for a person to read. The product ids
that are no packs go into the file of --reviewed, one on a line: a run with it sends their rows. A
pack is held out again on every run. When the larger one's product has its row in the table
already, the pair is listed with row_present true and counted rows_present_pack: this script never
deletes. The other counts (keyed, join_rows ...) do not know what is held out.

Output: ONE JSON object of ints on stdout, keys in the fixed order COUNT_KEYS; never a name, a
brand, an id or a key. The logs carry fixed words, ints and exception type names only. Post the
stdout line only: stderr may also hold the client library's own log lines, and the file of
--held-out names products and shops.

Exit codes: 0 when the switch is off or the run did its whole job; 2 when it did not (no client
configuration with the switch on, a failed or truncated read, APPLY with the key table missing,
a failed batch, a held-out file that exists or cannot be written, a bad argument).
"""
from __future__ import annotations

import argparse
import itertools
import json
import logging
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, FrozenSet, List, Optional, Tuple

from scripts import kb_seed_common as common

logger = logging.getLogger("kb_key_backfill")

FLAG = "ENABLE_KB_KEY_ROWS"
PREFIX = "[KB_KEY_ROWS]"
#: Migration 058 (CK2b-P2-3): the key table; this script is its only writer.
KEY_TABLE = "kb_product_keys"
PRODUCT_COLUMNS = "id,brand,name"
PRODUCT_ORDER = "id"
KEY_COLUMNS = "product_id,outcome,store_key,key_prefix"
KEY_ORDER = "product_id"
#: what the list of --held-out shows of an offer, besides product, size, shop and currency
OFFER_SHOWN = ("amount", "list_vs_sale", "last_seen", "canonical_url")
OFFER_COLUMNS = "variant_id,merchant_id,observed_currency," + ",".join(OFFER_SHOWN)
OFFER_ORDER = "id"
ON_CONFLICT = "product_id,key_version"
#: Migration 058's outcome list, in its order (058, lines 51-54): the dry run's three
#: partition outcomes, then the parser's refusal reasons. A later reason comes with its own
#: migration; until then such a row is counted skipped_unknown_reason and never sent.
TABLE_OUTCOMES = ("keyed", "copy_waits", "too_long",
                  "not_text", "placeholder", "non_latin_title", "no_house", "no_core", "fault")
#: Migration 058's bounds on product_id, store_key and key_prefix (058, lines 47-49, 55-60).
ID_HEAD = "fragrances|"
MIN_LEN = 14
MAX_LEN = 512
#: The codes of a relation that does not exist (scripts/cron_learning.py MISSING_TABLE_CODES).
MISSING_TABLE_CODES = ("42P01", "PGRST205")
OUTCOME_KEYS = TABLE_OUTCOMES[:3] + tuple("refused_" + r for r in TABLE_OUTCOMES[3:])
COUNT_KEYS = (
    "rows_read",
    "skipped_bad_id", "skipped_duplicate_id", "skipped_not_text", "skipped_unknown_reason",
    "skipped_table_check",
) + OUTCOME_KEYS + (
    "keys_distinct", "join_groups", "join_rows", "join_largest", "prefix_groups",
    "key_table_missing", "rows_present", "rows_present_same", "rows_present_changed",
    "rows_present_unread", "rows_present_pack", "rows_held_out", "rows_to_insert",
    "mode_apply", "rows_sent", "rows_inserted", "rows_insert_ignored", "write_failed",
)


def key_rows_mode() -> str:
    """off | dry | apply for the switch, read per call (never memoised)."""
    return common.run_mode(FLAG)


def _outside(path: str) -> str:
    """Both files name products, and the repository is public."""
    if Path(__file__).resolve().parents[1] in Path(path).resolve().parents:
        raise argparse.ArgumentTypeError("give a path outside the repository")
    return path


def _ids(path: str) -> FrozenSet[str]:
    """The product ids of a file, one on a line."""
    try:
        return frozenset(Path(_outside(path)).read_text(encoding="utf-8").splitlines())
    except OSError as exc:
        raise argparse.ArgumentTypeError(type(exc).__name__) from None


def _parse_args(argv: Optional[List[str]]) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="kb_key_backfill")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--held-out", metavar="FILE", type=_outside)
    p.add_argument("--reviewed", metavar="FILE", type=_ids, default=frozenset())
    return p.parse_args(argv if argv is not None else [])


def _kp() -> Any:
    """The key module, imported lazily (OFF loads nothing of the app)."""
    from app.services import kb_store_key as kp
    return kp


def _good_id(value: Any) -> bool:
    """A str of MIN_LEN to MAX_LEN characters that starts with ID_HEAD (058's bound)."""
    return isinstance(value, str) and MIN_LEN <= len(value) <= MAX_LEN and value.startswith(ID_HEAD)


def _meets_table(row: Dict[str, Any]) -> bool:
    """Every check of migration 058 on the five sent values (the belt). Pure; never raises."""
    if not _good_id(row.get("product_id")):
        return False
    version = row.get("key_version")
    if not (isinstance(version, str) and len(version) in (2, 3, 4) and version[0] == "k"
            and version[1:].isdigit() and version[1:].isascii()):
        return False
    outcome = row.get("outcome")
    if not isinstance(outcome, str) or outcome not in TABLE_OUTCOMES:
        return False
    store_key, prefix = row.get("store_key"), row.get("key_prefix")
    if (store_key is not None and not _good_id(store_key)) or (prefix is not None and not _good_id(prefix)):
        return False
    keyed = outcome == "keyed"
    if keyed != (store_key is not None) or keyed != (prefix is not None):
        return False
    return store_key is None or store_key.startswith(prefix + "|")


def build_row(product_id: Any, brand: Any, name: Any, kp: Any) -> Tuple[str, Optional[Dict[str, Any]]]:
    """(slot, row): slot a key of COUNT_KEYS, row the dict to send or None. Pure: no client, no log."""
    if not _good_id(product_id):
        return "skipped_bad_id", None
    if not isinstance(brand, str) or not isinstance(name, str):
        return "skipped_not_text", None
    parsed = kp.parse_listing(brand, name)
    key = kp.store_product_key(parsed)
    if not parsed.ok:
        if parsed.reason not in TABLE_OUTCOMES[3:]:
            return "skipped_unknown_reason", None
        outcome, store_key, prefix = parsed.reason, None, None
    elif parsed.copy_signal is not None:
        outcome, store_key, prefix = "copy_waits", None, None
    elif key is None:
        outcome, store_key, prefix = "too_long", None, None
    else:
        outcome, store_key, prefix = "keyed", key, kp.store_key_prefix(parsed)
    row = {"product_id": product_id, "key_version": kp.KEY_VERSION, "outcome": outcome,
           "store_key": store_key, "key_prefix": prefix}
    if not _meets_table(row):
        return "skipped_table_check", None
    slot = outcome if outcome in TABLE_OUTCOMES[:3] else "refused_" + outcome
    return slot, row


def _paged(client: Any, table: str, columns: str, order: str,
           filters: Tuple[Tuple[str, Tuple[Any, ...]], ...] = ()) -> Tuple[List[Dict[str, Any]], bool]:
    """Every row of one relation, page by page on a fresh builder; truncated when the last
    allowed page came back full."""
    pages, size = common.MAX_PAGES, common.PAGE_SIZE
    rows: List[Dict[str, Any]] = []
    truncated = False
    for page in range(pages):
        start = page * size
        query = client.table(table).select(columns)
        for name, args in filters:
            query = getattr(query, name)(*args)
        resp = query.order(order).range(start, start + size - 1).execute()
        data = getattr(resp, "data", None)
        if not isinstance(data, list):
            raise TypeError("page is not a list")
        rows.extend(r for r in data if isinstance(r, dict))
        if len(data) < size:
            break
        if page == pages - 1:
            truncated = True
    return rows, truncated


def read_products(client: Any) -> Tuple[List[Dict[str, Any]], bool]:
    return _paged(client, common.KB_PRODUCTS_TABLE, PRODUCT_COLUMNS, PRODUCT_ORDER)


def read_offers(client: Any) -> Tuple[List[Dict[str, Any]], bool]:
    return _paged(client, common.KB_OFFERS_TABLE, OFFER_COLUMNS, OFFER_ORDER)


def read_present(client: Any, version: str) -> Tuple[Dict[str, Tuple[Any, Any, Any]], bool]:
    rows, truncated = _paged(client, KEY_TABLE, KEY_COLUMNS, KEY_ORDER, (("eq", ("key_version", version)),))
    present = {r["product_id"]: (r.get("outcome"), r.get("store_key"), r.get("key_prefix"))
               for r in rows if isinstance(r.get("product_id"), str)}
    return present, truncated


def _missing_table(exc: BaseException) -> bool:
    return str(getattr(exc, "code", None)) in MISSING_TABLE_CODES


def unsaid_packs(offers: List[Dict[str, Any]], key_of: Dict[str, str]) -> List[Dict[str, Any]]:
    """The pairs of offers that may be a pack without saying so and its single bottle ("of_..."):
    one shop, one key, one currency, and the price of the larger size a whole multiple of the
    smaller one's. key_of: the store key of each keyed product. Pure."""
    shelves: Dict[Any, List[Dict[str, Any]]] = defaultdict(list)
    for offer in offers:
        pid, _bar, size = offer["variant_id"].rpartition("|")
        if pid in key_of and size.isdecimal() and int(size):  # "-": a size that nobody knows
            shelves[key_of[pid], offer["merchant_id"], offer["observed_currency"]].append(
                {"product_id": pid, "size_ml": int(size), **{name: offer[name] for name in OFFER_SHOWN}})
    found = []
    for (_key, shop, currency), shelf in shelves.items():
        for large, small in itertools.permutations(shelf, 2):
            # in thousandths: the table keeps no smaller part of a price
            times, rest = divmod(round(1000 * large["amount"]), round(1000 * small["amount"]))
            kinds = {large["list_vs_sale"], small["list_vs_sale"]}
            if (large["size_ml"] > small["size_ml"] and times > 1 and not rest
                    and kinds != {"list", "sale"}):
                found.append({"shop": shop, "currency": currency, **large,
                              **{"of_" + name: value for name, value in small.items()}})
    return sorted(found, key=lambda pair: [str(value) for value in pair.values()])


def plan_rows(products: List[Dict[str, Any]], offers: List[Dict[str, Any]],
              reviewed: FrozenSet[str], present: Dict[str, Tuple[Any, Any, Any]], missing: bool,
              kp: Any) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, int]]:
    """The rows to insert (in product_id order), the pairs of offers for a person to read, and the
    counts. Pure."""
    counts = dict.fromkeys(COUNT_KEYS, 0)
    counts["rows_read"] = len(products)
    counts["key_table_missing"] = int(missing)
    counts["rows_present"] = len(present)
    seen: set = set()
    built_ids: set = set()
    key_of: Dict[str, str] = {}
    to_insert: List[Dict[str, Any]] = []
    keys: Counter = Counter()
    prefixes: Counter = Counter()
    for row in products:
        pid = row.get("id")
        good = _good_id(pid)
        if good and pid in seen:
            counts["skipped_duplicate_id"] += 1
            continue
        if good:
            seen.add(pid)
        slot, built = build_row(pid, row.get("brand"), row.get("name"), kp)
        counts[slot] += 1
        if built is None:
            continue
        built_ids.add(pid)
        now = (built["outcome"], built["store_key"], built["key_prefix"])
        was = present.get(pid)
        if was is None:
            to_insert.append(built)
        elif was == now:
            counts["rows_present_same"] += 1
        else:
            counts["rows_present_changed"] += 1
        if built["outcome"] == "keyed":
            key_of[pid] = built["store_key"]
            keys[built["store_key"]] += 1
            prefixes[built["key_prefix"]] += 1
    counts["keys_distinct"] = len(keys)
    shared = [n for n in keys.values() if n > 1]
    counts["join_groups"], counts["join_rows"] = len(shared), sum(shared)
    counts["join_largest"] = max(shared) if shared else 0
    counts["prefix_groups"] = sum(1 for n in prefixes.values() if n > 1)
    counts["rows_present_unread"] = len(set(present) - built_ids)
    pairs = [dict(pair, row_present=pair["product_id"] in present)
             for pair in unsaid_packs(offers, key_of) if pair["product_id"] not in reviewed]
    held_out = {pair["product_id"] for pair in pairs if not pair["row_present"]}
    to_insert = [r for r in to_insert if r["product_id"] not in held_out]
    counts["rows_present_pack"] = len({pair["product_id"] for pair in pairs} - held_out)
    counts["rows_held_out"] = len(held_out)
    counts["rows_to_insert"] = len(to_insert)
    return sorted(to_insert, key=lambda r: r["product_id"]), pairs, counts


def write_held_out(path: str, pairs: List[Dict[str, Any]]) -> bool:
    """One JSON object on a line for each pair, in a new file: a list that stands there stays."""
    try:
        with open(path, "x", encoding="utf-8") as out:
            out.writelines(json.dumps(pair) + "\n" for pair in pairs)
    except OSError as exc:
        logger.warning("%s held-out list failed (%s)", PREFIX, type(exc).__name__)
        return False
    return True


def write_rows(client: Any, rows: List[Dict[str, Any]], counts: Dict[str, int]) -> bool:
    """Insert-ignore in batches of WRITE_BATCH; a failed batch stops the write (no later batch)."""
    size = common.WRITE_BATCH
    for start in range(0, len(rows), size):
        batch = rows[start:start + size]
        try:
            resp = client.table(KEY_TABLE).upsert(batch, on_conflict=ON_CONFLICT, ignore_duplicates=True).execute()
        except Exception as exc:  # noqa: BLE001 - a failed batch ends the run; the next run sends the rest
            logger.warning("%s write failed (%s)", PREFIX, type(exc).__name__)
            counts["write_failed"] = 1
            return False
        data = getattr(resp, "data", None)
        got = sum(1 for r in data if isinstance(r, dict)) if isinstance(data, list) else 0
        counts["rows_sent"] += len(batch)
        counts["rows_inserted"] += got
        counts["rows_insert_ignored"] += len(batch) - got
    return True


def _run(client: Any, mode: str, list_file: Optional[str], reviewed: FrozenSet[str]) -> int:
    kp = _kp()
    read: Dict[str, List[Dict[str, Any]]] = {}
    for what, reader in (("products", read_products), ("offers", read_offers)):
        try:
            read[what], cut = reader(client)
        except Exception as exc:  # noqa: BLE001 - a failed read ends the run with no counts
            logger.warning("%s read=%s failed (%s)", PREFIX, what, type(exc).__name__)
            return 2
        if cut:
            logger.warning("%s read=%s truncated rows=%d", PREFIX, what, len(read[what]))
            return 2
    missing = False
    try:
        present, cut = read_present(client, kp.KEY_VERSION)
    except Exception as exc:  # noqa: BLE001 - only the missing-table codes are not a failure
        if not _missing_table(exc):
            logger.warning("%s read=keys failed (%s)", PREFIX, type(exc).__name__)
            return 2
        logger.warning("%s read=keys absent (%s)", PREFIX, type(exc).__name__)
        present, cut, missing = {}, False, True
    if cut:
        logger.warning("%s read=keys truncated rows=%d", PREFIX, len(present))
        return 2
    rows, pairs, counts = plan_rows(read["products"], read["offers"], reviewed, present, missing, kp)
    if list_file is not None and not write_held_out(list_file, pairs):
        return 2
    counts["mode_apply"] = int(mode == common.MODE_APPLY)
    rc = 0
    if mode == common.MODE_APPLY:
        if missing:
            logger.warning("%s apply refused: key table absent; nothing sent", PREFIX)
            rc = 2
        elif not write_rows(client, rows, counts):
            rc = 2
    print(json.dumps(counts))
    return rc


def main(argv: Optional[List[str]] = None, client: Any = None) -> int:
    mode = key_rows_mode()
    if mode == common.MODE_OFF:
        logger.info("%s mode=off ENABLE_KB_KEY_ROWS not set; skipping run", PREFIX)
        return 0
    args = _parse_args(argv)
    mode = common.cli_mode(mode, args.dry_run)
    logger.info("%s mode=%s (apply inserts missing key rows; dry writes no row)", PREFIX, mode)
    client = common.resolve_client(client, PREFIX)
    if client is None:
        return 2
    return _run(client, mode, args.held_out, args.reviewed)


run = main


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    sys.exit(main(sys.argv[1:]))
