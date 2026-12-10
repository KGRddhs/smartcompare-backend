"""INC-TYPO1 TYPO-CORRECTION (ENABLE_TYPO_CORRECTION, default OFF, read per call).

A product name typed one letter off is taken as the one stored product it names. The step runs at
the two explicit-pair Step-1 points of structured_comparison_service (the sync entry and its stream
twin), after the Step-1 dicts are built and BEFORE the INC-R1 resolver hook:

    if _typo_correction.typo_correction_enabled():
        explicit_pair = _typo_correction.correct_explicit_pair(products, explicit_pair)

Switch off: the first statement is false and nothing else runs (no memo task, no read, no line).

THE RULE (R3; one typed side, the SANITISED Step-1 name; any failed step leaves the side as typed):
 1. text present; no Arabic-script letter in it.
 2. at most one typed concentration and one typed size; at least one identity word (the words of
    SV0's _core in order: the house fold, concentration phrases and sizes removed, the named LISTED
    house runs removed, audience, for, pour and padding words dropped).
 3. exactly one UNKNOWN identity word u (in no stored name, no stored brand, no house list).
 4. u is letters only, 6 letters or more, stands once as a plain Latin word, and is not one step
    from a house word (a listed house, an alias word or a stored brand word: none is ever edited).
 5. NEAR words: every stored identity word one step from u (optimal string alignment distance 1)
    such that some stored product holds every other typed identity word and owns each typed listed
    house; a typed word that the product's own brand run holds counts as held by that product only.
 6. exactly one near word, letters only, 6 letters or more.
 7. evidence: a typed listed house, or a typed concentration AND a typed size a product states.
 8. a typed concentration or size is stated by the product, or the product states none.
 9. with no typed listed house, the products passing 7 and 8 are of one house group.
10. the near word is a plain ASCII word of a passing product's display name, and no passing product
    comes from a marked row (a mis-decoded letter, an HTML entity or a backslash escape).
11. u is replaced by that display word in the typed word's case pattern; nothing else changes.
A LISTED house is a run of the app's three house lists or a member of an alias group of the price
service; any other stored brand string is no house for this rule.

THE NAMES MEMO (per process): two paged reads of the tables named by SV0's own constants through
the service-role client, on the module's OWN one-thread executor (the worker also builds the index).
A memo older than TYPO_MEMO_SECONDS, or none, makes the caller start ONE refresh (single flight until
the worker ends) and get what the memo holds or nothing: the caller never waits. A memo older than
TYPO_MAX_AGE_SECONDS is never used. A read past TYPO_MAX_PAGES pages of TYPO_PAGE_ROWS rows is an
overflow: no memo. An equal sha256 snapshot of the rows skips the index build and renews the memo's
age. One WARNING per memo window names the reason (an exception type or a constant). With the switch
on at import, the first load is submitted at once (the startup load); with it off nothing is.

One INFO line per call: [TYPO] a=<outcome> b=<outcome> fix_a=<stored word|-> fix_b=<stored word|->
names=<n> age_s=<n> ms=<n>. The typed text is never logged. Any fault restores both Step-1 dicts and
the pair; one WARNING per exception type. Nothing heavy is imported at the top of this module: the
price service, the stored-price step, the database service and the extraction service are imported
inside the functions that need them.
"""
from __future__ import annotations

import concurrent.futures
import hashlib
import json
import logging
import os
import re
import threading
import time
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

# --------------------------------------------------------------------------- the switch and the constants
TYPO_SWITCH = "ENABLE_TYPO_CORRECTION"
_TRUTHY = ("true", "1", "yes", "on")

#: A memo older than this starts one refresh on demand (the caller never waits).
TYPO_MEMO_SECONDS = 900
#: A memo older than this is never used (ruling ORCH-TYPO1-A: 26 hours).
TYPO_MAX_AGE_SECONDS = 26 * 3600
#: Rows per page of the paged reads.
TYPO_PAGE_ROWS = 500
#: Pages per table; reaching this bound is an overflow (no memo).
TYPO_MAX_PAGES = 200
#: The shortest typed word the rule edits, and the shortest word it writes.
TYPO_MIN_LEN = 6

_PRODUCT_COLUMNS = "id,brand,name,concentration"
_VARIANT_COLUMNS = "product_id,size_ml"

_LETTERS_RE = re.compile(r"[a-z]+\Z")
_PLAIN_RE = re.compile(r"[A-Za-z]+")
_BSL = chr(92)
_MARK_CHARS = (chr(0xC3), chr(0xC2), chr(0xFFFD))
_ENTITY_RE = re.compile(r"&#?[A-Za-z0-9]+;")
_ESCAPE_RE = re.compile(re.escape(_BSL) + "[A-Za-z0-9]")
# a plain ASCII token: a run of ASCII letters with no other letter glued to either side
_DISPLAY_RE = re.compile(r"(?<![^\W\d_])[A-Za-z]+(?![^\W\d_])")


def typo_correction_enabled() -> bool:
    """True iff ENABLE_TYPO_CORRECTION is truthy. Read PER CALL (the house idiom)."""
    return os.getenv(TYPO_SWITCH, "").strip().lower() in _TRUTHY


# --------------------------------------------------------------------------- seams (tests patch these)
_monotonic = time.monotonic


def _admin_client() -> Any:
    from app.services.database_service import get_admin_supabase_client

    return get_admin_supabase_client()


def _ps() -> Any:
    from app.services import price_service

    return price_service


def _sv() -> Any:
    from app.services import stored_price_fallback

    return stored_price_fallback


def _classify(text: str) -> Any:
    from app.services.extraction_service import classify_category_from_text

    return classify_category_from_text(text)


# --------------------------------------------------------------------------- text tools
def _is_arabic(text: str) -> bool:
    for ch in text or "":
        cp = ord(ch)
        if (0x0600 <= cp <= 0x06FF or 0x0750 <= cp <= 0x077F or 0x08A0 <= cp <= 0x08FF
                or 0xFB50 <= cp <= 0xFDFF or 0xFE70 <= cp <= 0xFEFF):
            return True
    return False


def _is_marked(text: Any) -> bool:
    """A mis-decoded letter mark, an HTML entity or a literal backslash escape."""
    if not isinstance(text, str) or not text:
        return False
    return (any(c in text for c in _MARK_CHARS) or bool(_ENTITY_RE.search(text))
            or bool(_ESCAPE_RE.search(text)))


def _display_tokens(text: Any) -> frozenset:
    """The plain ASCII tokens of a display name, case-folded."""
    return frozenset(m.lower() for m in _DISPLAY_RE.findall(text if isinstance(text, str) else ""))


def _osa(a: str, b: str) -> int:
    """Optimal-string-alignment distance."""
    rows = [list(range(len(b) + 1))]
    for i in range(1, len(a) + 1):
        row = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            row[j] = min(rows[i - 1][j] + 1, row[j - 1] + 1, rows[i - 1][j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                row[j] = min(row[j], rows[i - 2][j - 2] + 1)
        rows.append(row)
    return rows[len(a)][len(b)]


def _ordered_core(ps: Any, sv: Any, text: Any, runs: Sequence[Sequence[str]]) -> List[str]:
    """SV0's _core with the word order kept (the first occurrence of each word)."""
    work = sv._fold(ps, text)
    for pattern, _label in ps._CONCENTRATION_PATTERNS:
        work = pattern.sub(" ", work)
    work = ps._SIZE_ML_RE.sub(" ", work)
    work = ps._SIZE_OZ_RE.sub(" ", work)
    toks = list(sv._WORD_RE.findall(work))
    for run in runs:
        run = tuple(run)
        n = len(run)
        if n == 0:
            continue
        for k in range(len(toks) - n + 1):
            if tuple(toks[k:k + n]) == run:
                del toks[k:k + n]
                break
    drop = sv._audience_words(ps) | sv.SV0_FOR_WORDS | sv.SV0_PADDING_WORDS
    out, seen = [], set()
    for t in toks:
        if t in drop or t in seen:
            continue
        seen.add(t)
        out.append(t)
    return out


def _case_like(src: str, w: str) -> str:
    if len(src) > 1 and src.isupper():
        return w.upper()
    if src[:1].isupper():
        return w[:1].upper() + w[1:]
    return w


def _variants(u: str):
    yield u
    for k in range(len(u)):
        yield u[:k] + u[k + 1:]


def _dels(words: Iterable[str], min_len: int) -> Dict[str, set]:
    out: Dict[str, set] = defaultdict(set)
    for w in words:
        if _LETTERS_RE.match(w) and len(w) >= min_len:
            out[w].add(w)
            for k in range(len(w)):
                out[w[:k] + w[k + 1:]].add(w)
    return out


def _agrees(stated: Any, value: Any) -> bool:
    """Step 8: the product states the typed value, or states none."""
    return not stated or value in stated


def _row_fields(row: Any) -> Tuple[Any, Any, Any, Any]:
    if isinstance(row, dict):
        return row.get("brand"), row.get("name"), row.get("concentration"), row.get("sizes") or ()
    brand, name, conc, sizes = (tuple(row) + (None, None, None, None))[:4]
    return brand, name, conc, sizes or ()


# --------------------------------------------------------------------------- the catalogue and rule R3
class Catalogue:
    """The known names: one entry per stored row with a brand and a name, from rows of
    (brand, name, concentration, sizes). ``extra_houses`` / ``extra_alias_groups``: houses and alias
    groups added to the app's lists (none in production)."""

    def __init__(self, rows: Iterable[Any], extra_houses: Iterable[str] = (),
                 extra_alias_groups: Iterable[Iterable[str]] = ()) -> None:
        ps, sv = _ps(), _sv()
        self._ps, self._sv = ps, sv
        listed = {r for r in sv._known_runs(ps) if r}
        for house in extra_houses:
            run = tuple(sv._tokens(ps, house))
            if run:
                listed.add(run)
        self.listed_known = sorted(listed)  # SV0's KNOWN, for _own's third clause
        self.alias_groups = [frozenset(g) for g in sv._alias_groups(ps)] + [
            frozenset(g) for g in extra_alias_groups]
        alias_runs = set()
        for group in self.alias_groups:
            for member in group:
                run = tuple(sv._tokens(ps, member))
                if run:
                    alias_runs.add(run)
        self.listed_runs = sorted(listed | alias_runs, key=lambda t: (-len(t), t))
        self.listed_rank = {run: k for k, run in enumerate(self.listed_runs)}
        self.listed_by_first: Dict[str, List[Tuple[str, ...]]] = defaultdict(list)
        for run in self.listed_runs:
            self.listed_by_first[run[0]].append(run)
        brand_runs = set(listed)  # the listed runs plus every stored brand run: the house words
        self.prods: List[Dict[str, Any]] = []
        for row in rows:
            brand, name, conc, sizes = _row_fields(row)
            if not (isinstance(brand, str) and brand.strip() and isinstance(name, str) and name.strip()):
                continue
            whole, head, group = sv._brand_parts(ps, brand)
            for run in (whole, head):
                if run:
                    brand_runs.add(tuple(run))
            core = _ordered_core(ps, sv, name, [whole, head])
            concs = set(sv._conc_labels(ps, name))
            if isinstance(conc, str) and conc:
                concs.add(conc)
            stated = {int(s) for s in sizes if isinstance(s, int) and not isinstance(s, bool) and s > 0}
            stated |= {s for s in sv._sizes(ps, name) if s > 0}
            self.prods.append({
                "group": group, "core": core, "core_set": frozenset(core),
                "name_seq": tuple(sv._tokens(ps, name)), "brand_seq": tuple(whole),
                "concs": concs, "sizes": stated,
                "disp": _display_tokens(name),
                "marked": _is_marked(name) or _is_marked(brand),
                "names_listed": self._names_listed(tuple(whole)),
                "own_words": frozenset(whole) | frozenset(head),
            })
        house_words = {t for run in brand_runs for t in run} | {t for run in self.listed_runs for t in run}
        known = set(house_words)
        for p in self.prods:
            known.update(p["name_seq"])
            known.update(p["brand_seq"])
        self.known_words = frozenset(known)
        self.post_all: Dict[str, List[int]] = defaultdict(list)
        for i, p in enumerate(self.prods):
            for w in p["core"]:
                self.post_all[w].append(i)
        self.dels_all: Dict[str, set] = defaultdict(set)
        for w in self.post_all:
            self.dels_all[w].add(w)
            for k in range(len(w)):
                self.dels_all[w[:k] + w[k + 1:]].add(w)
        self.house_dels = _dels(house_words, 3)

    def _names_listed(self, whole: Tuple[str, ...]) -> bool:
        """The brand's tokens hold a listed run."""
        for t in set(whole):
            for run in self.listed_by_first.get(t, ()):
                if self._sv._occurs(run, whole):
                    return True
        return False

    def _owns(self, p: Dict[str, Any], run: Tuple[str, ...]) -> bool:
        """The product OWNS a typed listed run: SV0's _own, or its brand names no listed run and
        its name starts with the run (a shop's text as the brand of a house's row)."""
        row = {"whole": p["brand_seq"], "name_run": p["name_seq"]}
        if self._sv._own(run, row, self.alias_groups, self.listed_known):
            return True
        return (not p["names_listed"]) and tuple(p["name_seq"][:len(run)]) == tuple(run)

    def _near_house(self, u: str) -> bool:
        for d in _variants(u):
            for w in self.house_dels.get(d, ()):
                if w != u and _osa(u, w) == 1:
                    return True
        return False

    def _neighbours(self, u: str):
        seen = set()
        for d in _variants(u):
            for w in self.dels_all.get(d, ()):
                if w != u and w not in seen:
                    seen.add(w)
                    if _osa(u, w) == 1:
                        yield w

    def _typed_parts(self, text: str):
        ps, sv = self._ps, self._sv
        toks = sv._tokens(ps, text)
        cands = set()
        for t in set(toks):
            for run in self.listed_by_first.get(t, ()):
                cands.add(run)
        named = sorted((run for run in cands if sv._occurs(run, toks)), key=self.listed_rank.__getitem__)
        core = _ordered_core(ps, sv, text, named)
        return named, core, sv._conc_labels(ps, text), set(sv._sizes(ps, text))

    def correct(self, text: Any) -> Tuple[str, Optional[str]]:
        """(outcome, the corrected text or None) for one typed side."""
        outcome, fixed, _word = self._correct(text)
        return outcome, fixed

    def _correct(self, text: Any) -> Tuple[str, Optional[str], Optional[str]]:
        """(outcome, corrected text or None, the stored word fixed to or None)."""
        if not isinstance(text, str) or not text.strip():
            return "empty", None, None
        if _is_arabic(text):
            return "arabic", None, None
        named, core, concs, sizes = self._typed_parts(text)
        if len(concs) > 1:
            return "conc_ambiguous", None, None
        if len(sizes) > 1:
            return "size_ambiguous", None, None
        if not core:
            return "no_core", None, None
        unknown = [t for t in core if t not in self.known_words]
        if not unknown:
            return "all_known", None, None
        if len(unknown) > 1:
            return "several_unknown", None, None
        u = unknown[0]
        if not _LETTERS_RE.match(u):
            return "digit", None, None
        if len(u) < TYPO_MIN_LEN:
            return "short", None, None
        spans = [m for m in _PLAIN_RE.finditer(text) if m.group(0).lower() == u]
        if len(spans) != 1:
            return "not_plain", None, None
        if self._near_house(u):
            return "house_like", None, None
        rest = frozenset(t for t in core if t != u)

        def in_scope(i: int) -> bool:
            p = self.prods[i]
            if not (rest - p["own_words"]) <= p["core_set"]:  # its own brand run holds a typed word
                return False
            return all(self._owns(p, run) for run in named)

        words = []
        for w in self._neighbours(u):  # every stored word one step away counts, of any length or form
            prods = [i for i in self.post_all.get(w, ()) if in_scope(i)]
            if prods:
                words.append((w, prods))
        if not words:
            return "no_candidate", None, None
        if len(words) > 1:
            return "several", None, None
        w, prods = words[0]
        if not (_LETTERS_RE.match(w) and len(w) >= TYPO_MIN_LEN):
            return "short_target", None, None
        if not named:  # STEP 7: the evidence of a side with no typed listed house
            if not concs or not sizes:
                return "nohouse_needs_conc_size", None, None
            c, s = next(iter(concs)), next(iter(sizes))
            prods = [i for i in prods if c in self.prods[i]["concs"] and s in self.prods[i]["sizes"]]
            if not prods:
                return "nohouse_not_stated", None, None
        if concs:  # STEP 8
            c = next(iter(concs))
            prods = [i for i in prods if _agrees(self.prods[i]["concs"], c)]
            if not prods:
                return "conc_disagrees", None, None
        if sizes:
            s = next(iter(sizes))
            prods = [i for i in prods if _agrees(self.prods[i]["sizes"], s)]
            if not prods:
                return "size_disagrees", None, None
        if not named and len({self.prods[i]["group"] for i in prods}) > 1:  # STEP 9
            return "house_ambiguous", None, None
        if any(self.prods[i]["marked"] for i in prods):  # STEP 10: no marked row
            return "marked_row", None, None
        if not any(w in self.prods[i]["disp"] for i in prods):  # STEP 10: a clean display word
            return "not_display", None, None
        m = spans[0]
        return "corrected", text[:m.start()] + _case_like(m.group(0), w) + text[m.end():], w


# --------------------------------------------------------------------------- the names memo
class _Overflow(Exception):
    """A table read reached TYPO_MAX_PAGES pages."""


_LOCK = threading.Lock()
_EXECUTOR: Optional[concurrent.futures.ThreadPoolExecutor] = None


def _empty_state() -> Dict[str, Any]:
    return {
        "catalogue": None,       # the last good Catalogue (None: no usable load)
        "snapshot": None,        # the sha256 of the rows of the last good load
        "good_at": None,         # monotonic time of the last good load (an equal snapshot renews it)
        "tried_at": None,        # monotonic time of the newest refresh, good or failed
        "inflight": False,       # set before the submit; cleared only when the worker ends
        "warned_refresh": None,  # monotonic time of the last refresh WARNING
        "warned_age": None,      # monotonic time of the last age WARNING
        "warned_types": set(),   # exception types the hook warned about
    }


_STATE: Dict[str, Any] = _empty_state()


def _reset_for_tests() -> None:
    """Clear the memo, the in-flight mark and every warning memory (the executor stays)."""
    with _LOCK:
        fresh = _empty_state()
        _STATE.clear()
        _STATE.update(fresh)


def _executor() -> concurrent.futures.ThreadPoolExecutor:
    """The module's own one-thread executor, made on first use."""
    global _EXECUTOR
    with _LOCK:
        if _EXECUTOR is None:
            _EXECUTOR = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix="typo-memo")
        return _EXECUTOR


def _read_table(client: Any, table: str, columns: str) -> List[Any]:
    """One paged read, ordered by id; reaching the page bound raises _Overflow."""
    rows: List[Any] = []
    start = 0
    for _page in range(TYPO_MAX_PAGES):
        result = (
            client.table(table)
            .select(columns)
            .order("id")
            .range(start, start + TYPO_PAGE_ROWS - 1)
            .execute()
        )
        data = getattr(result, "data", None)
        if not isinstance(data, list):
            raise ValueError("not a list")
        rows.extend(data)
        if len(data) < TYPO_PAGE_ROWS:
            return rows
        start += TYPO_PAGE_ROWS
    raise _Overflow("page bound")


def _size_value(value: Any) -> Optional[int]:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, float) and value.is_integer() and value > 0:
        return int(value)
    return None


def _load_rows() -> List[Tuple[Any, Any, Any, Tuple[int, ...]]]:
    """The two paged reads (in the worker thread): rows of (brand, name, concentration, sizes)."""
    sv = _sv()
    client = _admin_client()
    if client is None:
        raise RuntimeError("no service-role client")
    products = _read_table(client, sv.SV0_PRODUCTS_TABLE, _PRODUCT_COLUMNS)
    variants = _read_table(client, sv.SV0_VARIANTS_TABLE, _VARIANT_COLUMNS)
    sizes: Dict[Any, set] = defaultdict(set)
    for row in variants:
        if not isinstance(row, dict) or row.get("product_id") is None:
            continue
        size = _size_value(row.get("size_ml"))
        if size is not None:
            sizes[row.get("product_id")].add(size)
    out = []
    for row in products:
        if not isinstance(row, dict):
            continue
        found = sizes.get(row.get("id"), ())
        out.append((row.get("brand"), row.get("name"), row.get("concentration"), tuple(sorted(found))))
    return out


def _snapshot(rows: Sequence[Any]) -> str:
    digest = hashlib.sha256()
    for row in rows:
        brand, name, conc, sizes = _row_fields(row)
        digest.update(json.dumps([brand, name, conc, list(sizes)], ensure_ascii=True, default=str).encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def _record_failure(reason: str, drop: bool = False) -> None:
    now = _monotonic()
    with _LOCK:
        _STATE["tried_at"] = now
        if drop:
            _STATE["catalogue"] = None
            _STATE["snapshot"] = None
            _STATE["good_at"] = None
        last = _STATE["warned_refresh"]
        warn = last is None or (now - last) >= TYPO_MEMO_SECONDS
        if warn:
            _STATE["warned_refresh"] = now
    if warn:
        logger.warning("[TYPO_MEMO] refresh failed reason=%s", reason)


def _refresh() -> None:
    """The worker body: the two reads, the sha256 snapshot, the index build (only when the snapshot
    changed), the memo. Never raises; clears the in-flight mark when it ends."""
    try:
        started = time.perf_counter()
        try:
            rows = _load_rows()
            snap = _snapshot(rows)
            with _LOCK:
                same = _STATE["snapshot"] == snap and _STATE["catalogue"] is not None
            catalogue = None if same else Catalogue(rows)
        except _Overflow:
            _record_failure("overflow", drop=True)
            return
        except Exception as exc:  # noqa: BLE001 - a failed read or build is a failed refresh
            _record_failure(type(exc).__name__)
            return
        now = _monotonic()
        with _LOCK:
            if catalogue is not None:
                _STATE["catalogue"] = catalogue
                _STATE["snapshot"] = snap
            _STATE["good_at"] = now
            _STATE["tried_at"] = now
        if catalogue is not None:
            logger.info("[TYPO_MEMO] built names=%d ms=%d", len(catalogue.prods),
                        int((time.perf_counter() - started) * 1000))
    except Exception as exc:  # noqa: BLE001 - the worker never raises
        try:
            _record_failure(type(exc).__name__)
        except Exception:  # noqa: BLE001
            pass
    finally:
        with _LOCK:
            _STATE["inflight"] = False


def _start_refresh() -> bool:
    """Submit ONE refresh to the module's own executor unless one is in flight; never waits."""
    with _LOCK:
        if _STATE["inflight"]:
            return False
        _STATE["inflight"] = True
    try:
        _executor().submit(_refresh)
        return True
    except Exception:  # noqa: BLE001 - an executor that takes no work: no refresh
        with _LOCK:
            _STATE["inflight"] = False
        return False


def _warn_age(now: float) -> None:
    with _LOCK:
        last = _STATE["warned_age"]
        warn = last is None or (now - last) >= TYPO_MEMO_SECONDS
        if warn:
            _STATE["warned_age"] = now
    if warn:
        logger.warning("[TYPO_MEMO] memo past the age bound: not used")


def _memo(now: float) -> Tuple[Optional[Catalogue], float, str]:
    """(the usable catalogue or None, its age in seconds, a state word). A memo that is missing or
    older than TYPO_MEMO_SECONDS starts ONE refresh; the caller never waits."""
    with _LOCK:
        catalogue = _STATE["catalogue"]
        good_at = _STATE["good_at"]
        tried_at = _STATE["tried_at"]
    if tried_at is None or (now - tried_at) >= TYPO_MEMO_SECONDS:
        _start_refresh()
    if catalogue is None or good_at is None:
        return None, 0.0, "no_memo"
    age = max(0.0, now - good_at)
    if age > TYPO_MAX_AGE_SECONDS:
        _warn_age(now)
        return None, age, "too_old"
    return catalogue, age, "ok"


# --------------------------------------------------------------------------- the hook
def _hold(products: Any) -> Optional[Tuple[List[Any], List[Optional[Dict[str, Any]]]]]:
    if not isinstance(products, list):
        return None
    return list(products), [dict(p) if isinstance(p, dict) else None for p in products]


def _restore(products: Any, held: Any) -> None:
    if held is None:
        return
    items, copies = held
    try:
        products[:] = items
        for item, saved in zip(items, copies, strict=True):
            if isinstance(item, dict) and saved is not None:
                item.clear()
                item.update(saved)
    except Exception:  # noqa: BLE001 - restoring is best effort
        pass


def _warn_fault(exc: BaseException) -> None:
    name = type(exc).__name__
    with _LOCK:
        seen = name in _STATE["warned_types"]
        _STATE["warned_types"].add(name)
    if not seen:
        logger.warning("[TYPO_HOOK] correction failed type=%s", name)


def _correct_pair(products: Any, explicit_pair: Any):
    catalogue, age, state = _memo(_monotonic())
    if catalogue is None:
        return explicit_pair, [state, state], ["-", "-"], 0, int(age)
    names = len(catalogue.prods)
    if not (isinstance(products, list) and len(products) >= 2
            and isinstance(explicit_pair, (tuple, list)) and len(explicit_pair) >= 2):
        return explicit_pair, ["no_pair", "no_pair"], ["-", "-"], names, int(age)
    pair = list(explicit_pair)
    outcomes, fixes, changed = [], [], False
    for i in (0, 1):
        product = products[i]
        if not isinstance(product, dict):
            outcomes.append("no_pair")
            fixes.append("-")
            continue
        outcome, fixed, word = catalogue._correct(product.get("name"))
        outcomes.append(outcome)
        fixes.append(word if outcome == "corrected" and word else "-")
        if outcome != "corrected":
            continue
        product["name"] = fixed
        product["search_query"] = fixed
        product["category"] = _classify(fixed)
        pair[i] = fixed
        changed = True
    if not changed:
        return explicit_pair, outcomes, fixes, names, int(age)
    result = tuple(pair) if isinstance(explicit_pair, tuple) else pair
    return result, outcomes, fixes, names, int(age)


def correct_explicit_pair(products: Any, explicit_pair: Any) -> Any:
    """The hook body (spec 3.1): rule R3 once per side on the Step-1 name (the sanitised text). A
    corrected side gets that one text in name and search_query, its category classified again,
    and the same text in its side of the pair; a side left alone keeps its dict and its raw text.
    Returns the pair. TOTAL: any fault restores both Step-1 dicts and the pair. Never waits."""
    started = time.perf_counter()
    held = _hold(products)
    try:
        result, outcomes, fixes, names, age = _correct_pair(products, explicit_pair)
    except Exception as exc:  # noqa: BLE001 - today's dicts and pair on any fault
        _restore(products, held)
        _warn_fault(exc)
        result, outcomes, fixes, names, age = explicit_pair, ["fault", "fault"], ["-", "-"], 0, 0
    try:
        logger.info("[TYPO] a=%s b=%s fix_a=%s fix_b=%s names=%d age_s=%d ms=%d", outcomes[0], outcomes[1],
                    fixes[0], fixes[1], names, age, int((time.perf_counter() - started) * 1000))
    except Exception:  # noqa: BLE001 - a log line never breaks the compare
        pass
    return result


# --------------------------------------------------------------------------- the startup load
def _startup() -> None:
    """At import: with the switch on, the first load goes to the module's own executor (off the
    loop); with it off nothing is submitted."""
    try:
        if typo_correction_enabled():
            _start_refresh()
    except Exception:  # noqa: BLE001 - an import never fails on the memo
        pass


_startup()
