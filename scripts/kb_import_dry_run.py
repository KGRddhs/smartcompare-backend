"""IMPORT-1 step 1: a counts-only dry run of outside product records (hand-run; writes nothing).

    python -B -m scripts.kb_import_dry_run RECORDS_FILE FACTS_FILE [--shape v1|A|B] [--now UTC]
        [--max-plain-bytes N]

The tool runs only as a module from the checkout's root (the form with -m above; a path to the
file does not work).
RECORDS_FILE holds one record per line (a name ending in .gz is read through gzip). It is read
line by line through the one bounded line reader, never whole. FACTS_FILE is one private UTF-8
JSON object {"merchants": [ ... ]} of our own facts per host; it never enters the repository.
Output: ONE JSON object of ints on stdout, keys in the fixed order DRY_KEYS, then one key
held_<word> for every hold word a category module of the registry declares (the judge's one
door), in the registry's order: none today, so the keys are DRY_KEYS. Never a title, a host,
an address, a brand, an id, a digest or a sample. A failure writes one fixed line
"dry run: <kind>" on stderr and exits 2 with nothing on stdout; an error nobody foresaw is the
kind "internal error (<the error's class name>)", never a trace. The script writes no file
(-B keeps the interpreter from writing its own cache files). Its memory grows with the file: two
32-byte digests for every distinct record and the distinct hosts that showed a refusal, about
1.5 GB at the line cap with long distinct hosts. The first of its two passes keeps at most
100,000 refusal keys and times (about 30 MB) and ends the run past them.

RECORDS_FILE is read twice, through the same line reader with the same bound and the same fail
kinds. The first pass feeds the judge's refusal memory: every record that reports a refusal,
every refusal line, and every refused line that still says a refusal (it closes its host); past
the memory's bound the run ends "dry run: records too many refusals". The second pass judges
every record against our facts and that memory; a refusal line is counted and never judged.
FACTS_FILE may also hold "import_closings" and "import_throttles", the closings and the throttle
spans already known; an entry of them that does not read ends the run "dry run: facts shape".

Before any house module is imported, the run refuses to start when an env file stands in a
folder of the house packages, in the checkout's root or in any folder above it (a house module
would load it when imported). This module imports the standard library and the record module
only; the judge and the category modules are imported after that check.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import sys
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from scripts import kb_import_record as rec

ENV_NAME = ".env"
SHAPES = ("v1", "A", "B")
DIGITS = "0123456789"
REFUSED_REASONS = ("past_refusal", "disguised", "host_closed", "robots_disallow", "terms_forbid")
HELD_REASONS = ("terms_not_read", "robots_not_read", "method_unknown", "category_not_live",
                "size_missing", "price_unclear", "currency_mismatch", "brand_unclear", "copy_scent",
                "bulk", "not_retail")
NAMED_CATEGORIES = ("perfume", "makeup", "skincare")
DRY_KEYS = (
    ("lines", "line_blank") + rec.LINE_REFUSALS + ("records", "dup_digest", "same_sighting")
    + tuple("refused_" + r for r in REFUSED_REASONS)
    + tuple("held_" + r for r in HELD_REASONS)
    + ("skipped_own_reader", "accepted_a", "accepted_b", "accepted_c", "accepted_stale",
       "cat_perfume", "cat_makeup", "cat_skincare", "cat_other", "cat_unknown",
       "conf_high", "conf_medium", "conf_low",
       "stock_stated", "stock_unstated", "hosts_with_refusal", "refused_stricter",
       "refusal_lines", "closings_new", "closings_own_reader", "throttle_marks", "builder_refused",
       "refusals_from_bad_lines")
)
_ACCEPTED_KEYS = {"level_a": "accepted_a", "level_b": "accepted_b", "level_c": "accepted_c"}


class _BadOption(Exception):
    """An option the run does not take."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> Any:
        raise _BadOption(message)


def _fail(kind: str) -> int:
    sys.stderr.write("dry run: %s\n" % kind)
    return 2


def env_file_above(path: Any) -> bool:
    """True when a directory entry named .env stands where a house module's upward search can meet it.

    The places: every folder of the two house packages (root/app and root/scripts, the root being
    the script's parent's parent), the root itself and every parent of the root. A house module
    searches from its own folder upward, so no folder of a package is left out.
    """
    root = Path(path).parent.parent
    places = [root]
    places.extend(root.parents)
    for package in ("app", "scripts"):
        for folder, _dirs, _files in os.walk(str(root / package)):
            places.append(Path(folder))
    return any(os.path.lexists(str(folder / ENV_NAME)) for folder in places)


def _plain_bound(text: Optional[str]) -> Optional[int]:
    if text is None:
        return rec.DEFAULT_PLAIN_BYTES
    if not text or len(text) > 20 or any(ch not in DIGITS for ch in text):
        return None
    value = int(text)
    return value if 1 <= value <= rec.MAX_PLAIN_BYTES else None


def _parse_args(argv: Optional[List[str]]) -> Optional[Tuple[Any, datetime, int]]:
    parser = _Parser(prog="kb_import_dry_run", add_help=False)
    parser.add_argument("records_file")
    parser.add_argument("facts_file")
    parser.add_argument("--shape", default="v1")
    parser.add_argument("--now", default=None)
    parser.add_argument("--max-plain-bytes", dest="max_plain_bytes", default=None)
    try:
        args = parser.parse_args(argv)
    except _BadOption:
        return None
    if args.shape not in SHAPES:
        return None
    bound = _plain_bound(args.max_plain_bytes)
    if bound is None:
        return None
    if args.now is None:
        now = datetime.now(timezone.utc)
    else:
        now = rec.parse_utc(args.now)
        if now is None or now.year > 9998:  # the future test adds five minutes to it
            return None
    return args, now, bound


def _read_facts(path: str) -> Tuple[Optional[List[Dict[str, Any]]], Dict[str, Any], Optional[str]]:
    try:
        with open(path, "rb") as handle:
            raw = handle.read()
    except OSError:
        return None, {}, "facts unreadable"
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return None, {}, "facts not json"
    rows = data.get("merchants") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return None, {}, "facts shape"
    return [r for r in rows if isinstance(r, dict)], data, None


def _time_or_none(value: Any) -> Tuple[Optional[datetime], bool]:
    """A time of the facts file: (the time, True); (None, True) for a null; (None, False) when it does not read."""
    if value is None:
        return None, True
    moment = rec.parse_utc(value)
    return moment, moment is not None


def _known_key(judge: Any, entry: Any) -> str:
    """The host key of one entry of the facts file's two optional keys; "" when it does not read (an
    empty key, or one that fails the record's host test)."""
    key = judge.host_key(entry.get("host")) if isinstance(entry, dict) else ""
    return key if key and rec._host(key) else ""


def _read_known(judge: Any, data: Dict[str, Any]) -> Optional[Tuple[Dict[Any, Any], Dict[Any, Any]]]:
    """The facts file's two optional keys (the closings and spans already known); None: facts shape."""
    closings: Dict[Any, Any] = {}
    throttles: Dict[Any, Any] = {}
    entries, marks = data.get("import_closings", []), data.get("import_throttles", [])
    if not isinstance(entries, list) or not isinstance(marks, list):
        return None
    for entry in entries:
        key = _known_key(judge, entry)
        if not key:
            return None
        opened, opened_ok = _time_or_none(entry.get("opened_at"))
        cleared, cleared_ok = _time_or_none(entry.get("cleared_at"))
        if not (opened_ok and cleared_ok):
            return None
        if opened is not None and cleared is not None and cleared < opened:
            return None
        closings[key] = closings.get(key, ()) + (judge.Closing(opened, cleared),)
    for entry in marks:
        key = _known_key(judge, entry)
        if not key:
            return None
        name, run = entry.get("collector"), entry.get("run_id")
        if not all(v is None or isinstance(v, str) for v in (name, run)):
            return None
        marked = rec.parse_utc(entry.get("marked_at"))
        last, last_ok = _time_or_none(entry.get("last_marked_at"))
        if marked is None or not last_ok:
            return None
        if last is not None and last < marked:
            return None
        throttles[(key, name)] = throttles.get((key, name), ()) + (judge.Throttle(run, marked, last),)
    return closings, throttles


def _reader_lists() -> Tuple[Tuple[str, ...], ...]:
    """The walker's own three reader lists, through its own loaders; a loader that fails gives none."""
    try:
        from scripts import cron_feed_walker as walker
    except Exception:
        return ()
    out = []
    for loader in ("reader_only_hosts", "salla_list_hosts", "zid_list_hosts"):
        try:
            out.append(tuple(h for h in getattr(walker, loader)() if isinstance(h, str)))
        except Exception:
            out.append(())
    return tuple(out)


def hold_keys(judge: Any, registry: Any) -> Tuple[str, ...]:
    """One key held_<word> per hold word a category module declares (the judge's one door): none today."""
    out: List[str] = []
    for module in getattr(registry, "modules", {}).values():
        try:
            words = judge.hold_words(module)
        except Exception:  # a module whose hold words raise declares nothing (the door holds it)
            words = ()
        for word in words:
            key = "held_" + word
            if key not in out:
                out.append(key)
    return tuple(out)


class _Counter:
    """The counts of one run; it keeps 32-byte digests only, never a record."""

    def __init__(self, judge: Any, facts: Any, registry: Any) -> None:
        self.judge = judge
        self.facts = facts
        self.registry = registry
        self.counts: Dict[str, int] = dict.fromkeys(DRY_KEYS + hold_keys(judge, registry), 0)
        self.digests: set = set()
        self.sightings: set = set()
        self.refusal_hosts: set = set()

    def line(self, result: Any) -> None:
        if result.refusal_line is not None:  # counted, never judged as a product
            self.counts["refusal_lines"] += 1
            self.refusal_hosts.add(result.refusal_line.host)
            return
        if result.record is None:
            self.counts[result.refusal] += 1
            return
        record = result.record
        self.counts["records"] += 1
        digest = hashlib.sha256(rec.canonical_bytes(record)).digest()
        if digest in self.digests:
            self.counts["dup_digest"] += 1
            return
        self.digests.add(digest)
        sighting = bytes.fromhex(rec.sighting_key(record))
        if sighting in self.sightings:
            self.counts["same_sighting"] += 1
        else:
            self.sightings.add(sighting)
        self.verdict(record, self.judge.judge(record, self.facts, self.registry))

    def verdict(self, record: Any, verdict: Any) -> None:
        c = self.counts
        if verdict.state == "refused":
            c["refused_" + verdict.reason] += 1
            if verdict.stricter:
                c["refused_stricter"] += 1
        elif verdict.state == "held":
            key = "held_" + verdict.reason
            c[key if key in c else "held_brand_unclear"] += 1  # a word it does not hold: the door's own word
        elif verdict.state == "skipped":
            c["skipped_own_reader"] += 1
        else:
            c[_ACCEPTED_KEYS[verdict.reason]] += 1
            c["conf_" + verdict.confidence] += 1
            if not verdict.fresh:
                c["accepted_stale"] += 1
            if self.builder_refused(record, verdict):
                c["builder_refused"] += 1
        category = verdict.category
        if category in NAMED_CATEGORIES:
            c["cat_" + category] += 1
        elif category == "unknown":
            c["cat_unknown"] += 1
        else:
            c["cat_other"] += 1
        stock = rec.effective_stock(record.offer)
        if stock == "in_stock":
            c["stock_stated"] += 1
        elif record.offer.stock == "in_stock":
            c["stock_unstated"] += 1
        if self.judge.has_past_refusal(record):
            self.refusal_hosts.add(record.source.host)

    def builder_refused(self, record: Any, verdict: Any) -> bool:
        """Answer 8: an accepted record whose module builds no product, no variant or, when fresh, no offer."""
        try:
            module = self.registry.get(verdict.category)
            row = self.judge._common().merchant_for_host(self.facts.by_host, record.source.host)
            product, variant, offers = module.build_rows(record, verdict, row)
        except Exception:  # a builder that raises builds nothing: counted
            return True
        return product is None or variant is None or (verdict.fresh and not offers)

    def memory_counts(self, memory: Any, known: Any, own: Any, bad_lines: int) -> None:
        """The refusal memory's counts of pass 1: never a host, a time or a run id."""
        new = memory.new_closing_keys(known)
        own_keys = {self.judge.host_key(h) for h in own}
        self.counts["closings_new"] = len(new)
        self.counts["closings_own_reader"] = len(new & own_keys)
        self.counts["throttle_marks"] = len(memory.new_throttle_keys(known))
        self.counts["refusals_from_bad_lines"] = bad_lines

    def result(self) -> Dict[str, int]:
        self.counts["hosts_with_refusal"] = len(self.refusal_hosts)
        return self.counts


def _blank(raw: bytes) -> bool:
    return not raw.strip(b" \t\r\n")


def _parse(raw: bytes, line_no: int, now: datetime, shape: str) -> Any:
    if shape == "v1":
        return rec.parse_line(raw, line_no, now)
    return rec.parse_shape_line(raw, line_no, now, shape, "shape_" + shape.lower(), "dry_run")


def _claims_future(obj: Any, now: datetime) -> bool:
    """True when a time the bad-line rule reads lies past the parser's future bound, whatever word
    refused the line (the parser tests the time last)."""
    if not isinstance(obj, dict):
        return False
    bound = now + timedelta(seconds=rec.FUTURE_SKEW_SECONDS)
    for part in (obj.get(rec.REFUSAL_KEY), obj.get("collection")):
        moment = rec.parse_utc(part.get("observed_at")) if isinstance(part, dict) else None
        if moment is not None and moment > bound:
            return True
    return False


def _bad_line(raw: bytes, shape: str, memory: Any, now: datetime) -> bool:
    """The bad-line rule on a refused line (True when it closed its host). A line that claims a time
    past the future bound closes its host with no lower end (timed=False)."""
    try:
        obj, refusal = rec._load(raw)
        if refusal is None and shape != "v1":
            obj = rec.adapt_shape(obj, shape, "shape_" + shape.lower(), "dry_run") if isinstance(obj, dict) else None
    except Exception:  # a line that cannot be held as an object names no host
        return False
    return refusal is None and memory.add_bad_line(obj, timed=not _claims_future(obj, now))


def _scan_file(path: str, shape: str, now: datetime, bound: int, memory: Any) -> Tuple[Optional[str], int]:
    """Pass 1: every refusal the file reports, into the memory; the fail kind and the bad lines that closed."""
    bad_lines = 0
    opener = gzip.open if path.endswith(".gz") else open
    try:
        with opener(path, "rb") as handle:
            for line_no, raw in rec.iter_lines(handle, max_plain=bound):
                if line_no > rec.MAX_LINES:
                    return "records too many lines", bad_lines
                if raw is None or _blank(raw):
                    continue
                result = _parse(raw, line_no, now, shape)
                if result.refusal_line is not None:
                    memory.add_refusal_line(result.refusal_line)
                elif result.record is not None:
                    memory.add_record(result.record)
                elif _bad_line(raw, shape, memory, now):
                    bad_lines += 1
    except rec.SourceTooBig:
        return "records too big", bad_lines
    except (OSError, EOFError, zlib.error):
        return "records unreadable", bad_lines
    return None, bad_lines


def _count_file(path: str, shape: str, now: datetime, bound: int, counter: _Counter) -> Optional[str]:
    """Pass 2: read the records file through iter_lines; the fail kind, or None when it was read whole."""
    opener = gzip.open if path.endswith(".gz") else open
    try:
        with opener(path, "rb") as handle:
            for line_no, raw in rec.iter_lines(handle, max_plain=bound):
                if line_no > rec.MAX_LINES:
                    return "records too many lines"
                counter.counts["lines"] += 1
                if raw is None:
                    counter.counts["line_too_long"] += 1
                elif _blank(raw):
                    counter.counts["line_blank"] += 1
                else:
                    counter.line(_parse(raw, line_no, now, shape))
    except rec.SourceTooBig:
        return "records too big"
    except (OSError, EOFError, zlib.error):
        return "records unreadable"
    return None


def _dry_run(argv: Optional[List[str]]) -> int:
    parsed = _parse_args(argv)
    if parsed is None:
        return _fail("bad option")
    args, now, bound = parsed
    rows, data, kind = _read_facts(args.facts_file)
    if kind is not None:
        return _fail(kind)
    from scripts import kb_import_categories as cats
    from scripts import kb_import_judge as judge

    known = _read_known(judge, data)
    if known is None:
        return _fail("facts shape")
    own = judge.own_reader_hosts(rows, _reader_lists())
    memory = judge.RefusalMemory(judge.build_snapshot(rows, now, own).by_host)
    try:
        kind, bad_lines = _scan_file(args.records_file, args.shape, now, bound, memory)
        if kind is not None:
            return _fail(kind)
        closings, throttles = memory.closings(known[0]), memory.throttles(known[1])
    except judge.TooManyRefusals:
        return _fail("records too many refusals")
    facts = judge.build_snapshot(rows, now, own, closings=closings, throttles=throttles)
    counter = _Counter(judge, facts, cats.CategoryRegistry(cats.REGISTRY))
    kind = _count_file(args.records_file, args.shape, now, bound, counter)
    if kind is not None:
        return _fail(kind)
    counter.memory_counts(memory, known[0], own, bad_lines)
    sys.stdout.write(json.dumps(counter.result()) + "\n")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    # Both chains of parents: the resolved path, and the path as it was typed (a house module
    # searches upward from the unresolved one when the checkout is reached through a link).
    if env_file_above(Path(__file__).resolve()) or env_file_above(Path(os.path.abspath(__file__))):
        return _fail("an env file stands above the checkout")
    try:
        return _dry_run(argv)
    except KeyboardInterrupt:
        return _fail("interrupted")
    except Exception as exc:  # never a trace: it could carry a record's text
        return _fail("internal error (%s)" % type(exc).__name__)


if __name__ == "__main__":
    sys.exit(main())
