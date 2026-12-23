"""IMPORT-1 step 3: the import job of outside product records, off and dry.

A hand-started job. ENABLE_KB_IMPORT is read once, first, by the house's mode
helper: unset or an off word ends the run with one line and builds no client; the
house's count-only words run it DRY; the word ``apply`` is refused with one line and
exit 2, because this change builds no write. KB_IMPORT_SOURCE names what one run
does: file, held, takedown, clear, reclose or prune. A DRY run reads the store and,
for file and reclose, one object of a private bucket, and prints counts only: the
module holds no write call of any kind and calls no store function but the size
reading.

The dry run of a file reads the object's bytes through the record module's one line
reader in three passes (the refusals, the judgement, then the rows of the offer
records only): between the passes it keeps one flat plan entry per accepted record,
never a parsed record or a built row. The plan's outcomes, AFTER, the counts of what
the app's two readers would lose and the dry ticket come from the plan module,
called through its one name. Every read of the store starts from a fresh request.

Every count is an integer; no line names a host, a title, a digest, an object name
or a knob value other than the checked source word. Exit 0: done; exit 2: every
refusal or failure.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import logging
import os
import re
import sys
import urllib.parse
import zlib
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterator, List, Optional, Tuple

from app.services import kb_serve
from scripts import kb_import_categories as cat
from scripts import kb_import_judge as judge
from scripts import kb_import_plan as plan
from scripts import kb_import_record as rec
from scripts import kb_seed_common as common

logger = logging.getLogger("cron_kb_import")

PREFIX = "[KB_IMPORT]"
FLAG = "ENABLE_KB_IMPORT"
SOURCES = ("file", "held", "takedown", "clear", "reclose", "prune")

RECORDS_TABLE = "kb_import_records"
BODIES_TABLE = "kb_import_bodies"
CLOSINGS_TABLE = "kb_import_host_closings"
THROTTLES_TABLE = "kb_import_throttles"
SIZE_RPC = "kb_import_staging_size"

#: The card's fresh window (the web service's default) and its future skew.
CARD_FRESH = timedelta(days=7)
CARD_SKEW = timedelta(seconds=kb_serve.FUTURE_SKEW_SECONDS)

#: Read bounds, read at call time.
CLOSINGS_MAX_ROWS = 1000000
SNAPSHOT_MAX_ROWS = 1000000
PAGE = 1000
KEYSET_PAGE = 500
KEYSET_MAX_ROWS = 10000000
#: One request's list of values holds at most IN_BYTES as it is sent; the rest of
#: its line is expected to stay under REST_MAX, but for a long size id read last (a
#: test checks it on invented data; the job does not enforce it).
IN_BYTES = 5000
REST_MAX = 1000

MIB = 1048576
MAX_BYTES_DEFAULT = 256 * MIB
MAX_BYTES_LOW = MIB
MAX_BYTES_HIGH = 1024 * MIB
HELD_LIMIT_DEFAULT = 50000
HELD_LIMIT_HIGH = 1000000

CLOSING_COLUMNS = "host,host_form,opened_at,cleared_at,created_at,opened_sha256"
SPAN_COLUMNS = "host,collector_name,run_id,marked_at,last_marked_at,marked_sha256"
NEWEST_COLUMNS = "record_sha256,observed_at"
STAGED_COLUMNS = (
    "record_sha256,offer_id_a,offer_id_b,offer_stamp,observed_at,write_state,"
    "offers_written"
)
PAIR_COLUMNS = STAGED_COLUMNS + ",variant_id,merchant_id"
OWN_COLUMNS = (
    "record_sha256,variant_id,offer_id_a,offer_id_b,offer_stamp,observed_at,"
    "offers_written,write_state"
)
TAKEDOWN_COLUMNS = "record_sha256,offer_id_a,offer_id_b,offer_stamp"
HELD_COLUMNS = "record_sha256,merchant_id"
BODY_COLUMNS = "record_sha256,record"
STAGED_STATES = ("written", "withdrawn", "replaced")
OFFER_ID_COLUMNS = ("offer_id_a", "offer_id_b")
SIZE_KEYS = ("records", "held", "bodies", "closings_open", "bytes")
LEVEL_KEYS = {"A": "accepted_a", "B": "accepted_b", "C": "accepted_c"}
OWN_MARKET = "BH"
PARTNER_METHOD = "partner_export"
DRY_RUN_OPTION = "--dry-run"
#: The staging store's own forms (its migration's checks): a closing's host and a
#: ruling word, both taken whole; a digest of 64 lower-case hex digits.
HOST_FORM_RE = re.compile(
    r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?([.][a-z0-9]([a-z0-9-]*[a-z0-9])?)+$"
)
HOST_MAX = 253
WORD_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")
HEX_RE = re.compile(r"[a-f0-9]{64}")
HOST_FORMS = ("source", "row", "stop")
DIGITS_RE = re.compile(r"[0-9]{1,20}")

OFF_LINE = "%s mode=off ENABLE_KB_IMPORT not set; skipping run"
APPLY_LINE = "%s mode=apply not built; refusing run"
MODE_LINE = "%s mode=%s source=%s"
TAKEN_DOWN_LINE = (
    "%s pairs_taken_down=%d: the outcome of these pairs assumes that the write"
    " removes the offer rows of their withdrawn or replaced staging rows first"
)
ALLOWED_LINE = (
    "%s a host added to KB_IMPORT_ALLOWED_HOSTS after this dry run moves the ticket:"
    " a second dry run follows such a change"
)


class _Stop(Exception):
    """A refusal or a failure that ends the run with exit 2: its count word and,
    for some words, a kind (a knob's name, a type name or a fail word)."""

    def __init__(self, word: str, kind: str = "") -> None:
        super().__init__(word)
        self.word = word
        self.kind = kind


class PassMismatch(Exception):
    """A record of the plan whose line, verdict or rows differ in the third pass."""


# ---------------------------------------------------------------------------
# knobs (read strictly: a value that does not read refuses the run)
# ---------------------------------------------------------------------------


def _strict_int(name: str, default: int, low: int, high: int) -> Optional[int]:
    """Unset reads the default; plain digits inside low..high read as that integer;
    anything else (blank, a sign, a fraction, inf, nan, out of range) is None."""
    raw = os.getenv(name)
    if raw is None:
        return default
    text = raw.strip()
    if not DIGITS_RE.fullmatch(text):
        return None
    value = int(text)
    return value if low <= value <= high else None


def _need(value: Any, name: str) -> Any:
    if value is None:
        raise _Stop("knob_refused", name)
    return value


def _text(name: str) -> Optional[str]:
    """One printable word of at most 512 characters, no blank inside; else None."""
    raw = os.getenv(name)
    text = raw.strip() if isinstance(raw, str) else ""
    if not text or len(text) > 512 or not text.isprintable():
        return None
    if any(ch.isspace() for ch in text):
        return None
    return text


def _host_form(key: str) -> bool:
    """True for the judge's stop key and for a host key the store's closing host
    form takes whole, at most HOST_MAX characters (so no percent sign, underscore
    or comma reaches a filter)."""
    if key == judge.STOP_KEY:
        return True
    return len(key) <= HOST_MAX and HOST_FORM_RE.fullmatch(key) is not None


def _host_knob(name: str) -> str:
    text = _text(name)
    key = judge.host_key(text) if text is not None else ""
    return _need(key if key and _host_form(key) else None, name)


def _word_knob(name: str) -> str:
    text = _text(name)
    ok = text is not None and WORD_RE.fullmatch(text) is not None
    return _need(text if ok else None, name)


def _allowed_hosts() -> frozenset:
    raw = os.getenv("KB_IMPORT_ALLOWED_HOSTS")
    if raw is None or not raw.strip():
        return frozenset()
    keys = set()
    for part in raw.split(","):
        key = judge.host_key(part.strip())
        if not key:
            raise _Stop("knob_refused", "KB_IMPORT_ALLOWED_HOSTS")
        keys.add(key)
    return frozenset(keys)


def _held_words() -> frozenset:
    """The judge's reasons a held row can carry: those of its REASONS that its own
    state rule reads as held (no refusal's, no skip's, no level's)."""
    words = (w for w in judge.REASONS if not w.startswith("level_"))
    return frozenset(w for w in words if judge._state(w) == "held")


def _held_reasons() -> Tuple[str, ...]:
    raw = os.getenv("KB_IMPORT_HELD_REASONS")
    if raw is None:
        return tuple(judge.REJUDGE_REASONS)
    words = tuple(part.strip() for part in raw.split(","))
    held = _held_words()
    if any(word not in held for word in words):
        raise _Stop("knob_refused", "KB_IMPORT_HELD_REASONS")
    if len(set(words)) != len(words):
        raise _Stop("knob_refused", "KB_IMPORT_HELD_REASONS")
    return words


def _knobs(source: str) -> Dict[str, Any]:
    """The source's own knobs, each read strictly, before any store call."""
    out: Dict[str, Any] = {}
    if source in ("file", "reclose"):
        out["bucket"] = _need(_text("KB_IMPORT_BUCKET"), "KB_IMPORT_BUCKET")
        out["object"] = _need(_text("KB_IMPORT_OBJECT"), "KB_IMPORT_OBJECT")
        size = _strict_int(
            "KB_IMPORT_MAX_BYTES",
            MAX_BYTES_DEFAULT,
            MAX_BYTES_LOW,
            MAX_BYTES_HIGH,
        )
        out["max_bytes"] = _need(size, "KB_IMPORT_MAX_BYTES")
    if source == "file":
        plain = _strict_int(
            "KB_IMPORT_PLAIN_BYTES",
            rec.DEFAULT_PLAIN_BYTES,
            1,
            rec.MAX_PLAIN_BYTES,
        )
        out["plain_bytes"] = _need(plain, "KB_IMPORT_PLAIN_BYTES")
        out["allowed"] = _allowed_hosts()
    if source == "held":
        out["reasons"] = _held_reasons()
        limit = _strict_int(
            "KB_IMPORT_HELD_LIMIT",
            HELD_LIMIT_DEFAULT,
            1,
            HELD_LIMIT_HIGH,
        )
        out["limit"] = _need(limit, "KB_IMPORT_HELD_LIMIT")
    if source == "takedown":
        out["host"] = _host_knob("KB_IMPORT_TAKEDOWN_HOST")
        out["ruling"] = _word_knob("KB_IMPORT_TAKEDOWN_RULING")
    if source == "clear":
        out["host"] = _host_knob("KB_IMPORT_CLEAR_HOST")
        out["ruling"] = _word_knob("KB_IMPORT_CLEAR_RULING")
        word = (os.getenv("KB_IMPORT_CLEAR_SUBDOMAINS") or "no").strip().lower()
        if word not in ("yes", "no"):
            raise _Stop("knob_refused", "KB_IMPORT_CLEAR_SUBDOMAINS")
        out["subdomains"] = word == "yes"
    return out


# ---------------------------------------------------------------------------
# store reads (each bounded; a raise or an answer that is not a list fails;
# every request is built afresh by the callable a reading helper is handed)
# ---------------------------------------------------------------------------


def fmt_z(moment: datetime) -> str:
    """A time as it is sent in a filter: UTC, microseconds kept, a Z, no '+'."""
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _read(build: Any) -> List[Any]:
    """One read: build() gives the query; its answer's data must be a list."""
    try:
        answer = build().execute()
    except Exception as exc:  # noqa: BLE001 - a failed read: exit 2, never zero rows
        raise _Stop("store_read_failed", type(exc).__name__) from None
    data = getattr(answer, "data", None)
    if not isinstance(data, list):
        raise _Stop("store_read_failed", type(data).__name__)
    return data


def _paged(build: Any, word: str) -> List[Any]:
    """Pages of at most PAGE rows by range, each from the count of rows received,
    until an empty answer; rows that reach the bound refuse with the read's own
    word. A page longer than PAGE or an item that is no mapping is a failed read."""
    rows: List[Any] = []
    start = 0
    while True:
        batch = _read(lambda: build().range(start, start + PAGE - 1))
        if len(batch) > PAGE:
            raise _Stop("store_read_failed", "page_size")
        for row in batch:
            if not isinstance(row, dict):
                raise _Stop("store_read_failed", "row_shape")
        if not batch:
            return rows
        rows.extend(batch)
        if len(rows) >= CLOSINGS_MAX_ROWS:
            raise _Stop(word)
        start += len(batch)


def _after(query: Any, key: str, last: Optional[str]) -> Any:
    """The keyset's filter: none on the first page, after the last key read on
    every later page (an empty value is never sent)."""
    return query if last is None else query.gt(key, last)


def _keyset(
    build: Any, key: str, page: int, limit: Optional[int] = None
) -> Iterator[List[Any]]:
    """Pages of at most page rows ordered by key, each after the last key read,
    until an empty answer (or limit rows in all when a limit is given). A page
    longer than the size asked for, an item that is no mapping, a key that is no
    text, a key twice in one page or a page that holds a key of the page before
    is a failed read (the store's own order of text is not assumed)."""
    last: Optional[str] = None
    prev: set = set()
    taken = 0
    while limit is None or taken < limit:
        size = page if limit is None else min(page, limit - taken)
        rows = _read(lambda: _after(build(), key, last).order(key).limit(size))
        if len(rows) > size:
            raise _Stop("store_read_failed", "page_size")
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get(key), str):
                raise _Stop("store_read_failed", "row_shape")
        if not rows:
            return
        keys = [row[key] for row in rows]
        if len(set(keys)) < len(keys) or prev.intersection(keys):
            raise _Stop("store_read_failed", "key_order")
        taken += len(rows)
        yield rows
        prev, last = set(keys), keys[-1]


def _rows_by_id(build: Any, each: Any) -> List[Any]:
    """Every row of a read by keyset on id, PAGE a page; each page is handed to
    each (the snapshot's row bound) as it arrives."""
    out: List[Any] = []
    for rows in _keyset(build, "id", PAGE):
        out.extend(each(rows))
    return out


def _listed(build: Any, batch: List[str]) -> List[Any]:
    """Every row of a read by a list of digests, by keyset on the digest (the
    table's primary key): at most as many rows as the list holds."""
    pages = _keyset(build, "record_sha256", KEYSET_PAGE, len(batch))
    return [row for page in pages for row in page]


def _list_text(values: List[str]) -> str:
    """The values as a list of a request holds them: each between quote marks, a
    backslash before each backslash and each quote mark, so that each reads back as
    it stands. The bound counts this same text."""
    escaped = (v.replace("\\", "\\\\").replace('"', '\\"') for v in values)
    return ",".join('"' + text + '"' for text in escaped)


def _in_list(query: Any, column: str, batch: List[str]) -> Any:
    """The query for the rows whose column holds a value of the list: the one place
    that sends a list, its text written here and not by the store client."""
    return query.filter(column, "in", "(" + _list_text(batch) + ")")


def _batches(values: List[str]) -> List[List[str]]:
    """The values in their order in lists of at most IN_BYTES as they are sent: a
    value costs its text in a list, percent-encoded whole, and three characters for
    a comma. Every list is formed before the first is used, so a value that alone
    costs more refuses the run before any request of its read."""
    out: List[List[str]] = []
    used = 0
    for value in values:
        cost = len(urllib.parse.quote(_list_text([value]), safe="")) + 3
        if cost > IN_BYTES:
            raise _Stop("id_over_bound")
        if not out or used + cost > IN_BYTES:
            out.append([])
            used = 0
        out[-1].append(value)
        used += cost
    return out


def _closing_query(store: Any) -> Any:
    query = store.table(CLOSINGS_TABLE).select(CLOSING_COLUMNS)
    return query.order("host").order("opened_sha256")


def _span_query(store: Any) -> Any:
    query = store.table(THROTTLES_TABLE).select(SPAN_COLUMNS)
    return query.order("host").order("marked_sha256")


def _open_query(store: Any, form: str, value: Any) -> Any:
    query = store.table(CLOSINGS_TABLE).select("host").is_("cleared_at", "null")
    if form == "like":
        query = query.like("host", value)
    elif form == "in":
        query = _in_list(query, "host", value)
    else:
        query = query.eq("host", value)
    return query.order("host").order("opened_sha256")


def _word_query(store: Any, key: str, sha: str) -> Any:
    query = store.table(CLOSINGS_TABLE).select("host")
    return query.eq("host", key).eq("opened_sha256", sha)


def _takedown_query(store: Any, batch: List[str]) -> Any:
    query = store.table(RECORDS_TABLE).select(TAKEDOWN_COLUMNS)
    return _in_list(query, "merchant_id", batch).eq("write_state", "written")


def _held_query(store: Any, reason: str) -> Any:
    query = store.table(RECORDS_TABLE).select(HELD_COLUMNS)
    return query.eq("state", "held").eq("reason", reason)


def _bodies_query(store: Any, batch: List[str]) -> Any:
    query = store.table(BODIES_TABLE).select(BODY_COLUMNS)
    return _in_list(query, "record_sha256", batch)


def _merchants_query(store: Any) -> Any:
    from app.services import merchant_registry as mr

    query = store.table(mr.KB_MERCHANTS_TABLE).select(common.READ_COLUMNS)
    return query.order("host")


def _merchants(store: Any) -> List[Dict[str, Any]]:
    """Every shop, in the shared helper's columns and order."""
    rows = _paged(lambda: _merchants_query(store), "merchants_over")
    if len(rows) >= common.PAGE_SIZE * common.MAX_PAGES:
        raise _Stop("merchants_over")
    return rows


def _time(value: Any) -> Optional[datetime]:
    return plan.parse_time(value)


def _known(store: Any) -> Tuple[Dict[str, Any], Dict[Any, Any]]:
    """Every closing (open and cleared) and every span of the store, as the judge
    reads them; a mark time that does not read closes its key (the stricter way)."""
    closings: Dict[str, Any] = {}
    for row in _paged(lambda: _closing_query(store), "closings_over"):
        key = judge.host_key(row.get("host")) if isinstance(row, dict) else ""
        if not key:
            continue
        cleared = _time(row.get("cleared_at"))
        item = judge.Closing(_time(row.get("opened_at")), cleared)
        closings[key] = closings.get(key, ()) + (item,)
    spans: Dict[Any, Any] = {}
    for row in _paged(lambda: _span_query(store), "closings_over"):
        key = judge.host_key(row.get("host")) if isinstance(row, dict) else ""
        if not key:
            continue
        marked = _time(row.get("marked_at"))
        if marked is None:
            closings[key] = closings.get(key, ()) + (judge.Closing(None),)
            continue
        name, run = row.get("collector_name"), row.get("run_id")
        item = judge.Throttle(run, marked, _time(row.get("last_marked_at")))
        spans[(key, name)] = spans.get((key, name), ()) + (item,)
    return closings, spans


def _download(store: Any, bucket: str, name: str, bound: int) -> bytes:
    try:
        data = store.storage.from_(bucket).download(name)
    except Exception as exc:  # noqa: BLE001 - a refused download is exit 2
        raise _Stop("source_refused", type(exc).__name__) from None
    if not isinstance(data, bytes):
        raise _Stop("source_refused", type(data).__name__)
    if len(data) > bound:
        raise _Stop("source_too_big")
    return data


def _size(store: Any) -> Dict[str, int]:
    """The staging store's size reading: a mapping of exactly its five counts."""
    try:
        data = getattr(store.rpc(SIZE_RPC, {}).execute(), "data", None)
    except Exception as exc:  # noqa: BLE001 - a failed read is exit 2
        raise _Stop("store_read_failed", type(exc).__name__) from None
    if not isinstance(data, dict) or set(data) != set(SIZE_KEYS):
        raise _Stop("store_read_failed", type(data).__name__)
    for key in SIZE_KEYS:
        value = data[key]
        if isinstance(value, bool) or not isinstance(value, int):
            raise _Stop("store_read_failed", type(value).__name__)
    return data


# ---------------------------------------------------------------------------
# the sources other than a file
# ---------------------------------------------------------------------------


def _dry_prune(store: Any, counts: Dict[str, int]) -> None:
    answer = _size(store)
    counts["staging_rows"] = answer["records"]
    counts["staging_held"] = answer["held"]
    counts["staging_bodies"] = answer["bodies"]
    counts["staging_bytes"] = answer["bytes"]
    counts["closings_open"] = answer["closings_open"]


def _dry_clear(store: Any, knobs: Dict[str, Any], counts: Dict[str, int]) -> None:
    key = knobs["host"]
    over = "closings_over"
    count = len(_paged(lambda: _open_query(store, "eq", key), over))
    if knobs["subdomains"]:
        count += len(_paged(lambda: _open_query(store, "like", "%." + key), over))
    parents = list(judge.host_chain(key)[1:])
    above = 0
    for batch in _batches(parents):
        above += len(_paged(lambda: _open_query(store, "in", batch), over))
    counts["clear_open"] = count
    counts["clear_parent_open"] = above


def _takedown_sha(key: str, word: str) -> str:
    """The take-down's own closing key: the sha256 hex of the UTF-8 bytes of
    "takedown", the host key and the ruling word, one per line, no final line
    break. A later change's write that inserts that closing must form it through
    this function."""
    text = "\n".join(("takedown", key, word))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _dry_takedown(store: Any, knobs: Dict[str, Any], counts: Dict[str, int]) -> None:
    """The take-down's own closing key is read first; then the shops."""
    key = knobs["host"]
    sha = _takedown_sha(key, knobs["ruling"])
    if _read(lambda: _word_query(store, key, sha)):
        raise _Stop("takedown_word_used")
    merchants = _merchants(store)
    hosts = []
    for row in merchants:
        host = row.get("host") if isinstance(row, dict) else None
        if not isinstance(host, str):
            continue
        if key == judge.STOP_KEY or judge.host_key(host) == key:
            hosts.append(host)
    hosts.sort()
    rows = offers = 0
    for batch in _batches(hosts):
        left = KEYSET_MAX_ROWS - rows
        pages = _keyset(
            lambda: _takedown_query(store, batch), "record_sha256", KEYSET_PAGE, left
        )
        for page in pages:
            rows += len(page)
            for row in page:
                offers += sum(1 for name in OFFER_ID_COLUMNS if row.get(name))
    if rows >= KEYSET_MAX_ROWS:
        raise _Stop("store_read_failed", "bound")
    counts["takedown_rows"] = rows
    counts["takedown_offers"] = offers


def _hex(value: Any) -> bool:
    return isinstance(value, str) and HEX_RE.fullmatch(value) is not None


def _save_closing(item: Any) -> None:
    """One closing of the save held to the store's checks a dry run can test: a
    mapping; its host's key in the closing host form; a host form of the store's;
    its key 64 hex digits; the cleared time and the clearing word set together, the
    time a time and the word in the store's form."""
    if not isinstance(item, dict):
        raise _Stop("source_unreadable", "save_shape")
    key = judge.host_key(item.get("host"))
    if not key or not _host_form(key) or item.get("host_form") not in HOST_FORMS:
        raise _Stop("source_unreadable", "save_shape")
    if not _hex(item.get("opened_sha256")):
        raise _Stop("source_unreadable", "save_shape")
    cleared, word = item.get("cleared_at"), item.get("clear_ruling")
    if (cleared is None) != (word is None):
        raise _Stop("source_unreadable", "save_shape")
    if cleared is None:
        return
    if _time(cleared) is None or not isinstance(word, str):
        raise _Stop("source_unreadable", "save_shape")
    if WORD_RE.fullmatch(word) is None:
        raise _Stop("source_unreadable", "save_shape")


def _save_span(item: Any) -> None:
    """One span of the save: a mapping; its host's key in the closing host form; its
    key 64 hex digits."""
    if not isinstance(item, dict):
        raise _Stop("source_unreadable", "save_shape")
    key = judge.host_key(item.get("host"))
    if not key or not _host_form(key) or not _hex(item.get("marked_sha256")):
        raise _Stop("source_unreadable", "save_shape")


def _dry_reclose(store: Any, knobs: Dict[str, Any], counts: Dict[str, int]) -> None:
    data = _download(store, knobs["bucket"], knobs["object"], knobs["max_bytes"])
    try:
        saved = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise _Stop("source_unreadable", "not_json") from None
    closings = saved.get("closings") if isinstance(saved, dict) else None
    spans = saved.get("spans") if isinstance(saved, dict) else None
    if not isinstance(closings, list) or not isinstance(spans, list):
        raise _Stop("source_unreadable", "save_shape")
    groups = set()
    still_open = 0
    for item in closings:
        _save_closing(item)
        if item.get("cleared_at") is None:
            still_open += 1
            continue
        ruling = str(item.get("clear_ruling"))
        groups.add((judge.host_key(item.get("host")), ruling))
    for item in spans:
        _save_span(item)
    counts["reclose_closings"] = len(closings)
    counts["reclose_spans"] = len(spans)
    counts["reclose_groups"] = len(groups)
    counts["reclose_open"] = still_open


def _dry_held(
    store: Any,
    knobs: Dict[str, Any],
    facts: Any,
    registry: Any,
    counts: Dict[str, int],
) -> None:
    keys = ("held_read", "held_no_body", "held_unreadable", "held_changed")
    counts.update(dict.fromkeys(keys + ("held_accepted", "truncated"), 0))
    limit = knobs["limit"]
    for reason in knobs["reasons"]:
        left = limit - counts["held_read"]
        pages = _keyset(
            lambda: _held_query(store, reason), "record_sha256", KEYSET_PAGE, left
        )
        for page in pages:
            counts["held_read"] += len(page)
            _held_page(store, page, reason, facts, registry, counts)
    if counts["held_read"] >= limit:
        counts["truncated"] = 1


def _held_page(
    store: Any,
    page: List[Any],
    reason: str,
    facts: Any,
    registry: Any,
    counts: Dict[str, int],
) -> None:
    shas = [str(row.get("record_sha256")) for row in page]
    bodies: Dict[str, Any] = {}
    for batch in _batches(shas):
        for row in _listed(lambda: _bodies_query(store, batch), batch):
            bodies[row["record_sha256"]] = row.get("record")
    for sha in shas:
        if sha not in bodies:
            counts["held_no_body"] += 1
            continue
        record = rec.from_canonical(bodies[sha])
        if record is None or rec.record_digest(record) != sha:
            counts["held_unreadable"] += 1
            continue
        verdict = judge.judge(record, facts, registry)
        if (verdict.state, verdict.reason) != ("held", reason):
            counts["held_changed"] += 1
        if verdict.state == "accepted":
            counts["held_accepted"] += 1


# ---------------------------------------------------------------------------
# the dry run of a file: the passes
# ---------------------------------------------------------------------------


def _blank(raw: bytes) -> bool:
    return not raw.strip(b" \t\r\n")


def _lines(data: bytes, name: str, plain: int) -> Iterator[Tuple[int, Any]]:
    """The object's lines through the record module's one reader; the line bound is
    the record module's, read at call time."""
    try:
        if name.endswith(".gz"):
            handle: Any = gzip.GzipFile(fileobj=io.BytesIO(data), mode="rb")
        else:
            handle = io.BytesIO(data)
        for line_no, raw in rec.iter_lines(handle, max_plain=plain):
            if line_no > rec.MAX_LINES:
                raise _Stop("source_unreadable", "too_many_lines")
            yield line_no, raw
    except rec.SourceTooBig:
        raise _Stop("source_unreadable", "plain_too_big") from None
    except (OSError, EOFError, zlib.error):
        raise _Stop("source_unreadable", "not_readable") from None


def _claims_future(obj: Any, now: datetime) -> bool:
    """True when a time the bad-line rule reads lies past the parser's future bound."""
    if not isinstance(obj, dict):
        return False
    bound = now + timedelta(seconds=rec.FUTURE_SKEW_SECONDS)
    for part in (obj.get(rec.REFUSAL_KEY), obj.get("collection")):
        if not isinstance(part, dict):
            continue
        seen = rec.parse_utc(part.get("observed_at"))
        if seen is not None and seen > bound:
            return True
    return False


def _bad_line(raw: bytes, memory: Any, now: datetime) -> bool:
    """The bad-line rule on a refused line (True when it closed its host)."""
    try:
        obj, refusal = rec._load(raw)
    except Exception:  # noqa: BLE001 - a line that cannot be held names no host
        return False
    timed = not _claims_future(obj, now)
    return refusal is None and memory.add_bad_line(obj, timed=timed)


def _pass_one(data: bytes, knobs: Dict[str, Any], memory: Any, now: datetime) -> int:
    """Pass 1: every refusal the object reports, into the memory; the bad lines."""
    bad = 0
    for line_no, raw in _lines(data, knobs["object"], knobs["plain_bytes"]):
        if raw is None or _blank(raw):
            continue
        result = rec.parse_line(raw, line_no, now)
        if result.refusal_line is not None:
            memory.add_refusal_line(result.refusal_line)
        elif result.record is not None:
            memory.add_record(result.record)
        elif _bad_line(raw, memory, now):
            bad += 1
    return bad


def _plan_entry(line_no: int, record: Any, merchant_id: str, variant_id: str) -> Any:
    """One accepted record as the plan keeps it: flat, never the parsed record."""
    return plan.PlanRecord(
        line_no=line_no,
        record_sha256=rec.record_digest(record),
        merchant_id=merchant_id,
        variant_id=variant_id,
        observed_at=rec.observed_at_of(record),
    )


class _Plan:
    """What pass 2 keeps: the flat entries and small sets of text (one digest set),
    never a built row or a list or a mapping per record."""

    def __init__(self) -> None:
        self.entries: List[Any] = []
        self.digests: set = set()
        self.products: set = set()
        self.outside: set = set()
        self.not_allowed = 0


def _accepted(
    record: Any,
    verdict: Any,
    line_no: int,
    facts: Any,
    registry: Any,
    knobs: Dict[str, Any],
    kept: _Plan,
    counts: Dict[str, int],
) -> None:
    """One accepted record: its counts, then its plan entry (its rows are formed
    again in pass 3, for an offer record only)."""
    counts[LEVEL_KEYS.get(verdict.level, "accepted_c")] += 1
    if not verdict.fresh:
        counts["accepted_stale"] += 1
    row = common.merchant_for_host(facts.by_host, record.source.host)
    host = row.get("host") if isinstance(row, dict) else None
    if not isinstance(host, str):
        counts["builder_refused"] += 1
        return
    if judge.host_key(host) not in knobs["allowed"]:
        kept.not_allowed += 1
    if row.get("country") != OWN_MARKET:
        kept.outside.add(host)
    try:
        module = registry.get(verdict.category)
        product, variant, offers = module.build_rows(record, verdict, row)
    except Exception:  # noqa: BLE001 - a builder that raises builds nothing: counted
        product, variant, offers = None, None, []
    if product is None or variant is None or (verdict.fresh and not offers):
        counts["builder_refused"] += 1
        return
    entry = _plan_entry(line_no, record, host, verdict.variant_id)
    if entry.observed_at is None:
        counts["builder_refused"] += 1
        return
    if entry.record_sha256 in kept.digests:
        counts["dup_digest"] += 1
        return
    kept.digests.add(entry.record_sha256)
    kept.entries.append(entry)
    if isinstance(verdict.product_id, str):
        kept.products.add(verdict.product_id)


def _pass_two(
    data: bytes,
    knobs: Dict[str, Any],
    facts: Any,
    registry: Any,
    now: datetime,
    counts: Dict[str, int],
) -> _Plan:
    """Pass 2: every line judged against the snapshot; the plan kept flat (each
    parsed record and its built rows are dropped once its entry is formed)."""
    kept = _Plan()
    for line_no, raw in _lines(data, knobs["object"], knobs["plain_bytes"]):
        counts["lines"] += 1
        if raw is None:
            counts["line_too_long"] += 1
            continue
        if _blank(raw):
            counts["line_blank"] += 1
            continue
        result = rec.parse_line(raw, line_no, now)
        if result.refusal_line is not None:
            counts["refusal_lines"] += 1
            continue
        record = result.record
        if record is None:
            word = str(result.refusal)
            counts[word] = counts.get(word, 0) + 1
            continue
        counts["records"] += 1
        if record.collection.method == PARTNER_METHOD:
            counts["partner_records"] += 1
        verdict = judge.judge(record, facts, registry)
        if verdict.state == "accepted":
            _accepted(record, verdict, line_no, facts, registry, knobs, kept, counts)
        else:
            word = "%s_%s" % (verdict.state, verdict.reason)
            counts[word] = counts.get(word, 0) + 1
    return kept


def _planned_row(
    offer: Dict[str, Any], oid: str, stamp: str, columns: List[str]
) -> Dict[str, Any]:
    """One planned row as the store would read it back: exactly the snapshot's
    columns, an id of its own, the shop's one stamp as text, the amount a number."""
    out: Dict[str, Any] = {}
    for name in columns:
        if name == "id":
            out[name] = oid
        elif name in ("first_seen", "last_seen"):
            out[name] = stamp
        elif name == "amount":
            out[name] = float(offer["amount"])
        else:
            out[name] = offer.get(name)
    return out


def _pass_three(
    data: bytes,
    knobs: Dict[str, Any],
    facts: Any,
    registry: Any,
    now: datetime,
    kept: _Plan,
    outcomes: Dict[str, str],
    stamps: Any,
    seen: Any,
    columns: List[str],
) -> Dict[str, List[Dict[str, Any]]]:
    """Pass 3, read only: the line of every offer record parsed and judged again
    against the same facts, its rows formed then and counted toward the snapshot's
    row bound. A record that no longer agrees with pass 2 is an internal error."""
    wanted: Dict[int, Any] = {}
    for entry in kept.entries:
        if outcomes.get(entry.record_sha256) == "offer":
            wanted[entry.line_no] = entry
    out: Dict[str, List[Dict[str, Any]]] = {}
    if not wanted:
        return out
    for line_no, raw in _lines(data, knobs["object"], knobs["plain_bytes"]):
        entry = wanted.get(line_no)
        if entry is None:
            continue
        record = rec.parse_line(raw, line_no, now).record if raw else None
        if record is None or rec.record_digest(record) != entry.record_sha256:
            raise PassMismatch("line")
        verdict = judge.judge(record, facts, registry)
        row = common.merchant_for_host(facts.by_host, record.source.host)
        host = row.get("host") if isinstance(row, dict) else None
        same = (verdict.state, host, verdict.variant_id)
        if same != ("accepted", entry.merchant_id, entry.variant_id):
            raise PassMismatch("verdict")
        module = registry.get(verdict.category)
        product, variant, offers = module.build_rows(record, verdict, row)
        if product is None or variant is None or (verdict.fresh and not offers):
            raise PassMismatch("rows")
        stamp = fmt_z(stamps[entry.merchant_id])
        made = []
        for index, offer in enumerate(offers):
            oid = "planned-%d-%d" % (line_no, index)
            made.append(_planned_row(offer, oid, stamp, columns))
        out[entry.record_sha256] = seen.count(made)
    if len(out) != len(wanted):
        raise PassMismatch("missing")
    return out


# ---------------------------------------------------------------------------
# the dry run of a file: the plan's reads, the snapshot, the model, the ticket
# ---------------------------------------------------------------------------


class _Rows:
    """The snapshot's offer rows by id (each once) and the count of rows read and
    planned."""

    def __init__(self) -> None:
        self.by_id: Dict[str, Any] = {}
        self.read = 0

    def count(self, rows: List[Any]) -> List[Any]:
        self.read += len(rows)
        if self.read > SNAPSHOT_MAX_ROWS:
            raise _Stop("d4_snapshot_over")
        return rows

    def add(self, rows: List[Any]) -> List[Any]:
        for row in self.count(rows):
            if isinstance(row, dict) and isinstance(row.get("id"), str):
                self.by_id.setdefault(row["id"], row)
        return rows


def _offers(store: Any, columns: str) -> Any:
    return store.table(common.KB_OFFERS_TABLE).select(columns)


def _known_query(store: Any, batch: List[str]) -> Any:
    query = store.table(RECORDS_TABLE).select("record_sha256")
    return _in_list(query, "record_sha256", batch)


def _pair_offers_query(store: Any, columns: str, shop: str, batch: List[str]) -> Any:
    query = _offers(store, columns).eq("merchant_id", shop)
    return _in_list(query, "variant_id", batch)


def _pair_records_query(store: Any, shop: str, batch: List[str]) -> Any:
    query = store.table(RECORDS_TABLE).select(PAIR_COLUMNS).eq("merchant_id", shop)
    return _in_list(query, "variant_id", batch).gt("offers_written", 0)


def _shop_query(store: Any, columns: str, shop: str, since: str) -> Any:
    return _offers(store, columns).eq("merchant_id", shop).gte("last_seen", since)


def _shop_top_query(store: Any, shop: str) -> Any:
    query = _offers(store, "last_seen").eq("merchant_id", shop)
    return query.order("last_seen", desc=True).limit(1)


def _own_query(store: Any, shop: str) -> Any:
    query = store.table(RECORDS_TABLE).select(OWN_COLUMNS).eq("merchant_id", shop)
    return query.eq("write_state", "written").gt("offers_written", 0)


def _sizes_query(store: Any, columns: str, batch: List[str], since: str) -> Any:
    query = _offers(store, columns)
    return _in_list(query, "variant_id", batch).gte("last_seen", since)


def _variants_query(store: Any, batch: List[str]) -> Any:
    query = store.table(common.KB_VARIANTS_TABLE).select("id,product_id")
    return _in_list(query, "product_id", batch)


def _with_pair(rows: List[Any], shop: str, batch: List[str]) -> Iterator[Any]:
    """Each row with its pair; a row of no pair of the list is a failed read."""
    for row in rows:
        pair = (row.get("variant_id"), row.get("merchant_id"))
        if pair[1] != shop or pair[0] not in batch:
            raise _Stop("store_read_failed", "row_pair")
        yield pair, row


def _cut(row: Dict[str, Any], columns: str) -> Dict[str, Any]:
    return {name: row.get(name) for name in columns.split(",")}


def _pair_reads(store: Any, kept: _Plan, seen: _Rows, columns: str) -> Any:
    """The records already staged, each planned pair's newest staged record (by
    its time, then by its digest), its offer rows of any age and its staging
    rows: read only, two reads for each list of a shop's planned sizes. A staged
    time that does not read is a failed read."""
    shas = [entry.record_sha256 for entry in kept.entries]
    known = set()
    for batch in _batches(shas):
        for row in _listed(lambda: _known_query(store, batch), batch):
            known.add(row["record_sha256"])
    staged_newest: Dict[Any, Any] = {}
    pair_rows: Dict[Any, Any] = {}
    staging: Dict[Any, Any] = {}
    sizes: Dict[str, set] = {}
    for entry in kept.entries:
        pair = (entry.variant_id, entry.merchant_id)
        staged_newest[pair], pair_rows[pair], staging[pair] = None, [], []
        sizes.setdefault(entry.merchant_id, set()).add(entry.variant_id)
    lists: List[Tuple[str, List[str]]] = []
    for shop in sorted(sizes):
        lists.extend((shop, batch) for batch in _batches(sorted(sizes[shop])))
    ranks: Dict[Any, Any] = {}
    for shop, batch in lists:
        offers = _rows_by_id(
            lambda: _pair_offers_query(store, columns, shop, batch), seen.add
        )
        for pair, row in _with_pair(offers, shop, batch):
            pair_rows[pair].append(row)
        pages = _keyset(
            lambda: _pair_records_query(store, shop, batch),
            "record_sha256",
            KEYSET_PAGE,
        )
        for page in pages:
            for pair, row in _with_pair(seen.count(page), shop, batch):
                moment = _time(row.get("observed_at"))
                if moment is None:
                    raise _Stop("store_read_failed", "row_time")
                rank = (moment, row["record_sha256"])
                if pair not in ranks or rank > ranks[pair]:
                    ranks[pair] = rank
                    staged_newest[pair] = _cut(row, NEWEST_COLUMNS)
                if row.get("write_state") in STAGED_STATES:
                    staging[pair].append(_cut(row, STAGED_COLUMNS))
    return known, staged_newest, pair_rows, staging


def _snapshot(
    store: Any,
    kept: _Plan,
    seen: _Rows,
    columns: str,
    now: datetime,
    days: int,
) -> Any:
    """The readers' snapshot, read once: each shop's rows of the lookback, its
    newest of any age and its own written staging rows; every shop's rows of the
    planned sizes; the planned products' sizes and their rows of the card's fresh
    window. Returns each shop's newest, the products' sizes and the shops' own
    staging rows; the offer rows go into seen, page by page. A shop's newest that
    is no mapping or lacks its time's field is a failed read."""
    since = fmt_z((now - timedelta(days=days)).replace(microsecond=0))
    shop_newest: Dict[str, Any] = {}
    own_rows: List[Any] = []
    for shop in sorted({entry.merchant_id for entry in kept.entries}):
        _rows_by_id(lambda: _shop_query(store, columns, shop, since), seen.add)
        rows = seen.count(_read(lambda: _shop_top_query(store, shop)))
        if rows and (not isinstance(rows[0], dict) or "last_seen" not in rows[0]):
            raise _Stop("store_read_failed", "row_shape")
        shop_newest[shop] = rows[0]["last_seen"] if rows else None
        own = _keyset(lambda: _own_query(store, shop), "record_sha256", KEYSET_PAGE)
        for page in own:
            own_rows.extend(seen.count(page))
    sizes = sorted({entry.variant_id for entry in kept.entries})
    for batch in _batches(sizes):
        _rows_by_id(lambda: _sizes_query(store, columns, batch, since), seen.add)
    products: Dict[str, List[str]] = {}
    pids = sorted(kept.products)
    for batch in _batches(pids):
        for row in _rows_by_id(lambda: _variants_query(store, batch), seen.count):
            if not isinstance(row, dict) or not isinstance(row.get("id"), str):
                continue
            if isinstance(row.get("product_id"), str):
                products.setdefault(row["product_id"], []).append(row["id"])
    vids = sorted({vid for ids in products.values() for vid in ids})
    fresh = fmt_z(now - CARD_FRESH)
    for batch in _batches(vids):
        _rows_by_id(lambda: _sizes_query(store, columns, batch, fresh), seen.add)
    return shop_newest, products, own_rows


def _taken_down(staging: Dict[Any, Any]) -> int:
    """Planned pairs whose staging rows hold a withdrawn or replaced row."""
    taken = 0
    for rows in staging.values():
        states = {row.get("write_state") for row in rows if isinstance(row, dict)}
        if states & set(plan.TAKEN_DOWN):
            taken += 1
    return taken


def _dry_file(
    store: Any,
    knobs: Dict[str, Any],
    merchants: List[Any],
    now: datetime,
    counts: Dict[str, int],
) -> None:
    from app.services import deny_hosts as dh
    from app.services import stored_price_fallback as spf

    known_closings, known_spans = _known(store)
    data = _download(store, knobs["bucket"], knobs["object"], knobs["max_bytes"])
    sha = hashlib.sha256(data).hexdigest()
    own = judge.own_reader_hosts(merchants, ())
    memory = judge.RefusalMemory(judge.build_snapshot(merchants, now, own).by_host)
    try:
        bad = _pass_one(data, knobs, memory, now)
    except judge.TooManyRefusals:
        raise _Stop("refusals_over_cap") from None
    closings = memory.closings(known_closings)
    spans = memory.throttles(known_spans)
    facts = judge.build_snapshot(
        merchants,
        now,
        own,
        closings=closings,
        throttles=spans,
    )
    registry = cat.CategoryRegistry(cat.REGISTRY)
    keys = ("lines", "line_blank", "records", "refusal_lines", "dup_digest")
    keys += rec.LINE_REFUSALS + tuple(LEVEL_KEYS.values())
    keys += ("accepted_stale", "builder_refused", "partner_records")
    counts.update(dict.fromkeys(keys, 0))
    kept = _pass_two(data, knobs, facts, registry, now, counts)
    counts["closings_new"] = len(memory.new_closing_keys(known_closings))
    counts["throttle_marks_new"] = len(memory.new_throttle_keys(known_spans))
    counts["refusals_from_bad_lines"] = bad
    seen = _Rows()
    columns = spf.SV0_OFFER_COLUMNS
    known, staged_newest, pair_rows, staging = _pair_reads(store, kept, seen, columns)
    outcomes = plan.plan_outcomes(
        kept.entries,
        known=known,
        staged_newest=staged_newest,
        pair_rows=pair_rows,
        staging_rows=staging,
    )
    counts.update(plan.outcome_counts(outcomes))
    taken = _taken_down(staging)
    stamps = plan.shop_stamps(kept.entries)
    names = columns.split(",")
    new_rows = _pass_three(
        data, knobs, facts, registry, now, kept, outcomes, stamps, seen, names
    )
    del data
    empty = sum(1 for rows in new_rows.values() if not rows)
    days = spf.SV0_OFFER_LOOKBACK_DAYS
    shop_newest, products, own_rows = _snapshot(store, kept, seen, columns, now, days)
    before = list(seen.by_id.values())
    every_staged = [row for rows in staging.values() for row in rows]
    own_ids = plan.own_row_ids(before, every_staged + own_rows)
    after = plan.after_rows(
        before,
        records=kept.entries,
        outcomes=outcomes,
        staging_rows=dict(staging),
        new_rows=new_rows,
    )
    planned = [row["id"] for rows in new_rows.values() for row in rows]
    shops = {}
    for row in merchants:
        if isinstance(row, dict) and isinstance(row.get("host"), str):
            shops[row["host"]] = row
    model = plan.d4_model_counts(
        before,
        after,
        now=now,
        shop_newest=shop_newest,
        planned=planned,
        own=own_ids,
        products=products,
        shops=shops,
        dh=dh,
        card_fresh=CARD_FRESH,
        card_skew=CARD_SKEW,
        source_allowed=common.kb_leaf().kb_source_allowed,
    )
    counts.update(model)
    outside = len(kept.outside)
    partner = counts["partner_records"]
    counts.update(
        {
            "record_known": counts["d4_known"],
            "pair_newer": counts["d4_pair_newer"],
            "hosts_not_allowed": kept.not_allowed,
            "hosts_outside_bh": outside,
            "d4_hosts_outside_bh": outside,
            "d4_partner_records": partner,
            "pairs_taken_down": taken,
            "offer_records_no_rows": empty,
        }
    )
    counts["dry_ticket"] = plan.dry_ticket(sha, counts)
    if taken > 0:
        logger.info(TAKEN_DOWN_LINE, PREFIX, taken)
    logger.info(ALLOWED_LINE, PREFIX)


# ---------------------------------------------------------------------------
# the run
# ---------------------------------------------------------------------------


def _dry(mode: str, client: Any, counts: Dict[str, int]) -> None:
    source = (os.getenv("KB_IMPORT_SOURCE") or "").strip().lower()
    if source not in SOURCES:
        raise _Stop("knob_refused", "KB_IMPORT_SOURCE")
    knobs = _knobs(source)
    logger.info(MODE_LINE, PREFIX, mode, source)
    store = common.resolve_client(client, PREFIX)
    if store is None:
        raise _Stop("no_client")
    now = common._now()
    if source == "prune":
        _dry_prune(store, counts)
        return
    if source == "clear":
        _dry_clear(store, knobs, counts)
        return
    if source == "reclose":
        _dry_reclose(store, knobs, counts)
        return
    if source == "takedown":
        _dry_takedown(store, knobs, counts)
        return
    merchants = _merchants(store)
    if source == "file":
        _dry_file(store, knobs, merchants, now, counts)
        return
    closings, spans = _known(store)
    own = judge.own_reader_hosts(merchants, ())
    facts = judge.build_snapshot(
        merchants,
        now,
        own,
        closings=closings,
        throttles=spans,
    )
    registry = cat.CategoryRegistry(cat.REGISTRY)
    _dry_held(store, knobs, facts, registry, counts)


def _say(word: str, kind: str) -> None:
    """The one WARNING line of a refusal or a failure (the pinned forms)."""
    if word == "knob_refused":
        logger.warning("%s knob refused (%s)", PREFIX, kind)
    elif word == "store_read_failed":
        logger.warning("%s store read failed (%s)", PREFIX, kind)
    elif word == "source_refused":
        logger.warning("%s source refused (%s)", PREFIX, kind)
    elif word == "source_too_big":
        logger.warning("%s source too big", PREFIX)
    elif word == "source_unreadable":
        logger.warning("%s source unreadable (%s)", PREFIX, kind)
    elif word != "no_client":
        logger.warning("%s refused %s", PREFIX, word)


def _args(argv: Optional[List[str]]) -> Tuple[bool, bool]:
    """The one option --dry-run: (given, clean); clean is False when any other
    argument stands. There is no help option and nothing is printed."""
    words = list(sys.argv[1:] if argv is None else argv)
    extra = [word for word in words if word != DRY_RUN_OPTION]
    return len(extra) < len(words), not extra


def main(argv: Optional[List[str]] = None, client: Any = None) -> int:
    """Off, dry or the refused apply; returns the exit code (0 done, 2 refused)."""
    mode = common.run_mode(FLAG)
    if mode == common.MODE_OFF:
        logger.info(OFF_LINE, PREFIX)
        return 0
    dry_run, clean = _args(argv)
    if not clean:
        logger.warning("%s refused %s", PREFIX, "bad_argument")
        common.log_counts(PREFIX, {"bad_argument": 1})
        return 2
    mode = common.cli_mode(mode, dry_run)
    if mode == common.MODE_APPLY:
        logger.warning(APPLY_LINE, PREFIX)
        return 2
    counts: Dict[str, int] = {}
    code = 0
    try:
        _dry(mode, client, counts)
    except _Stop as stop:
        word, kind = stop.word, stop.kind
        _say(word, kind)
        counts = {word: 1}
        code = 2
    except Exception as exc:  # noqa: BLE001 - its type name only, never its text
        logger.warning("%s internal error (%s)", PREFIX, type(exc).__name__)
        counts = {"internal_error": 1}
        code = 2
    common.log_counts(PREFIX, counts)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
