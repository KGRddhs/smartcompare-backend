"""CK2b-P2 step P2-4: the key backfill, the only writer of the key table of migration 058.

The switch ENABLE_KB_KEY_ROWS is read per call, as the first statement of main, by the shared
run_mode: unset, blank, false, 0, no, off, the word dry and any other value are OFF (nothing is
read, nothing of the app is loaded, no client is made); true, 1, yes and on are DRY; the exact
word apply (any case, spaces stripped) is APPLY. The --dry-run option downgrades APPLY to DRY and
never upgrades OFF. Run by hand: python -m scripts.kb_key_backfill [--dry-run].

The work: every product row (id, brand, name) is read in pages ordered by id; its key row is
parse_listing(brand, name) of app/services/kb_store_key.py, then store_product_key and
store_key_prefix of that same result; the present rows of its key version are read once. DRY
writes nothing.
APPLY inserts the missing rows (insert-ignore on product id and key version), never updates and
never deletes; a present row that differs is counted and skipped.

Output: ONE JSON object of ints on stdout, keys in the fixed order COUNT_KEYS; never a name, a
brand, an id or a key. The logs carry fixed words, ints and exception type names only. Post the
stdout line only: stderr may also hold the client library's own log lines.

Exit codes: 0 when the switch is off or the run did its whole job; 2 when it did not (no client
configuration with the switch on, a failed or truncated read, APPLY with the key table missing,
a failed batch, a bad argument).
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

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
    "rows_present_unread", "rows_to_insert",
    "mode_apply", "rows_sent", "rows_inserted", "rows_insert_ignored", "write_failed",
)


def key_rows_mode() -> str:
    """off | dry | apply for the switch, read per call (never memoised)."""
    return common.run_mode(FLAG)


def _parse_args(argv: Optional[List[str]]) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="kb_key_backfill")
    p.add_argument("--dry-run", action="store_true")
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


def read_present(client: Any, version: str) -> Tuple[Dict[str, Tuple[Any, Any, Any]], bool]:
    rows, truncated = _paged(client, KEY_TABLE, KEY_COLUMNS, KEY_ORDER, (("eq", ("key_version", version)),))
    present = {r["product_id"]: (r.get("outcome"), r.get("store_key"), r.get("key_prefix"))
               for r in rows if isinstance(r.get("product_id"), str)}
    return present, truncated


def _missing_table(exc: BaseException) -> bool:
    return str(getattr(exc, "code", None)) in MISSING_TABLE_CODES


def plan_rows(products: List[Dict[str, Any]], present: Dict[str, Tuple[Any, Any, Any]], missing: bool,
              kp: Any) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """The rows to insert (in product_id order) and the counts. Pure."""
    counts = dict.fromkeys(COUNT_KEYS, 0)
    counts["rows_read"] = len(products)
    counts["key_table_missing"] = int(missing)
    counts["rows_present"] = len(present)
    seen: set = set()
    built_ids: set = set()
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
            keys[built["store_key"]] += 1
            prefixes[built["key_prefix"]] += 1
    counts["keys_distinct"] = len(keys)
    shared = [n for n in keys.values() if n > 1]
    counts["join_groups"], counts["join_rows"] = len(shared), sum(shared)
    counts["join_largest"] = max(shared) if shared else 0
    counts["prefix_groups"] = sum(1 for n in prefixes.values() if n > 1)
    counts["rows_present_unread"] = len(set(present) - built_ids)
    counts["rows_to_insert"] = len(to_insert)
    return sorted(to_insert, key=lambda r: r["product_id"]), counts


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


def _run(client: Any, mode: str) -> int:
    kp = _kp()
    try:
        products, cut = read_products(client)
    except Exception as exc:  # noqa: BLE001 - a failed read ends the run with no counts
        logger.warning("%s read=products failed (%s)", PREFIX, type(exc).__name__)
        return 2
    if cut:
        logger.warning("%s read=products truncated rows=%d", PREFIX, len(products))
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
    rows, counts = plan_rows(products, present, missing, kp)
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
    logger.info("%s mode=%s (apply inserts missing key rows; dry writes nothing)", PREFIX, mode)
    client = common.resolve_client(client, PREFIX)
    if client is None:
        return 2
    return _run(client, mode)


run = main


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    sys.exit(main(sys.argv[1:]))
