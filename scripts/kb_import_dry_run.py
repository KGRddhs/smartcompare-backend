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
1.5 GB at the line cap with long distinct hosts.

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
from datetime import datetime, timezone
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
       "stock_stated", "stock_unstated", "hosts_with_refusal", "refused_stricter")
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


def _read_facts(path: str) -> Tuple[Optional[List[Dict[str, Any]]], Optional[str]]:
    try:
        with open(path, "rb") as handle:
            raw = handle.read()
    except OSError:
        return None, "facts unreadable"
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return None, "facts not json"
    rows = data.get("merchants") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return None, "facts shape"
    return [r for r in rows if isinstance(r, dict)], None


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
        for word in judge.hold_words(module):
            key = "held_" + word
            if key not in DRY_KEYS and key not in out:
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
            c["held_" + verdict.reason] += 1
        elif verdict.state == "skipped":
            c["skipped_own_reader"] += 1
        else:
            c[_ACCEPTED_KEYS[verdict.reason]] += 1
            c["conf_" + verdict.confidence] += 1
            if not verdict.fresh:
                c["accepted_stale"] += 1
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

    def result(self) -> Dict[str, int]:
        self.counts["hosts_with_refusal"] = len(self.refusal_hosts)
        return self.counts


def _blank(raw: bytes) -> bool:
    return not raw.strip(b" \t\r\n")


def _count_file(path: str, shape: str, now: datetime, bound: int, counter: _Counter) -> Optional[str]:
    """Read the records file through iter_lines; the fail kind, or None when it was read whole."""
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
                elif shape == "v1":
                    counter.line(rec.parse_line(raw, line_no, now))
                else:
                    counter.line(rec.parse_shape_line(raw, line_no, now, shape, "shape_" + shape.lower(),
                                                      "dry_run"))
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
    rows, kind = _read_facts(args.facts_file)
    if kind is not None:
        return _fail(kind)
    from scripts import kb_import_categories as cats
    from scripts import kb_import_judge as judge

    own = judge.own_reader_hosts(rows, _reader_lists())
    facts = judge.build_snapshot(rows, now, own)
    counter = _Counter(judge, facts, cats.CategoryRegistry(cats.REGISTRY))
    kind = _count_file(args.records_file, args.shape, now, bound, counter)
    if kind is not None:
        return _fail(kind)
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
