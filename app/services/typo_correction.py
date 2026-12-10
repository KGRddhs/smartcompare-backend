"""INC-TYPO1 TYPO-CORRECTION (ENABLE_TYPO_CORRECTION, default OFF, read per call).

A product name typed one letter off is taken as the one stored product it names. The step runs at
the two explicit-pair Step-1 points of structured_comparison_service (the sync entry and its stream
twin), after the Step-1 dicts are built and BEFORE the INC-R1 resolver hook:

    if _typo_correction.typo_correction_enabled():
        explicit_pair = await _typo_correction.correct_explicit_pair(products, explicit_pair)

Switch off: the first statement is false and nothing else runs (no job, no read, no line).

THE RULE (R3; one typed side, the SANITISED Step-1 name; any failed step leaves the side as typed):
 1. text present; no Arabic-script letter in it.
 2. at most one typed concentration and one typed size; at least one identity word (the words of
    SV0's _core in order: the house fold, concentration phrases and sizes removed, the named LISTED
    house runs removed, audience, for, pour and padding words dropped).
 3. exactly one UNKNOWN identity word u (in no stored name, no stored brand, no house list).
 4. u is letters only, 6 letters or more, stands once as a plain Latin word (no other letter and no
    combining mark glued to it, once in the fold's tokens, no separator |, U+00BB or :: in the side as
    the house fold sees it: trade, registered and copyright marks dropped, lower-cased, NFKD, combining
    marks dropped), and is not one step from a house word (a listed house, an alias word or a stored
    brand word: none is ever edited).
 5. NEAR words: every stored identity word one step from u (optimal string alignment distance 1)
    such that some stored product holds every other typed identity word and owns each typed listed
    house; a typed word that the product's own brand run holds counts as held by that product only.
 6. exactly one near word, letters only, 6 letters or more.
 7. evidence: a typed listed house, or a typed concentration AND a typed size a product states, or,
    with ENABLE_TYPO_SIZE_EVIDENCE also on, a typed size alone (no concentration) a product states,
    under rule (c): another typed identity word besides u, and every product left holds exactly the
    typed identity words with the near word for u, none of them through its own brand.
 8. a typed concentration or size is stated by the product, or the product states none.
 9. with no typed listed house, or when every typed listed run is only an alias member (ruling
    ORCH-TYPO1-B), the products passing 7 and 8 are of one house group.
10. the near word is a plain ASCII word of a passing product's display name, and no passing product
    comes from a marked row (a mis-decoded letter, an HTML entity or a backslash escape).
11. u is replaced by that display word in the typed word's case pattern; nothing else changes.
A LISTED house is a run of the app's three house lists or a member of an alias group of the price
service; any other stored brand string is no house for this rule. A stored brand or name is read with
every character whose lower-cased NFKD form holds |, U+00BB or : replaced by a space (the house fold
NFKD-folds first, then drops everything after |, U+00BB or ::).

THE NAMES MEMO (per process; ruling ORCH-TYPO1-B: a memo corrects only when CONFIRMED CURRENT). The MARKER
is two one-row requests, no names: the products table's row count and newest change time, then the
variants table's (FIX2 R4, relay M: a size stored, changed or deleted is seen too). The full refresh reads
the whole marker first, then the two paged reads of the tables named by SV0's own constants through the
service-role client, the sha256 snapshot and the index build, all on the module's OWN one-thread
executor; one job at a time. Per compare:
- within TYPO_MEMO_SECONDS of a failed or overflowed refresh (the startup load counts): no correction
  ("backoff") and no job (FIX2 R3);
- no memo: no correction ("no_memo"); the refresh starts when no job runs;
- built more than TYPO_MAX_AGE_SECONDS ago: never used ("too_old", one WARNING per memo window); the
  refresh starts when no job runs;
- confirmed less than TYPO_MEMO_SECONDS ago: used;
- a job running: no correction ("busy") and no wait;
- else ONE marker job; the compare awaits its ANSWER (a future the job sets when it settles, FIX2 R2) on
  the loop at most TYPO_MARKER_WAIT_SECONDS, cancelling neither: in time and unchanged, the memo is
  confirmed and used; changed ("changed"), failed ("marker_failed") or late ("late"): no correction,
  and that job runs the full refresh at once (the compare does not wait for it).
A read past TYPO_MAX_PAGES pages of TYPO_PAGE_ROWS rows is an overflow: no memo. An equal snapshot skips the
index build and renews the build time. With the switch on at import the first load is submitted at once
(the startup load); with it off nothing is. Stated limit: the change time is the start time of the
writing transaction, so a long transaction can write rows older than a marker already read.

One INFO line per call: [TYPO] a=<outcome> b=<outcome> fix_a=<stored word|-> fix_b=<stored word|->
names=<n> age_s=<n> ms=<n> marker=<-|confirmed|changed|late|failed> marker_ms=<n>. The typed text is never
logged. Any fault restores both Step-1 dicts and the pair; one WARNING per exception type. Nothing heavy is
imported at the top of this module: the price service, the stored-price step, the database service and the
extraction service are imported inside the functions that need them.
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import functools
import hashlib
import json
import logging
import os
import re
import threading
import time
import unicodedata
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

# --------------------------------------------------------------------------- the switch and the constants
TYPO_SWITCH = "ENABLE_TYPO_CORRECTION"
TYPO_SIZE_SWITCH = "ENABLE_TYPO_SIZE_EVIDENCE"  # INC-TYPO2: read only inside rule R3's step 7
_TRUTHY = ("true", "1", "yes", "on")

#: The confirmation window: a memo confirmed less than this ago is used without a marker read.
TYPO_MEMO_SECONDS = 900
#: The longest a compare awaits a marker read (ruling ORCH-TYPO1-B); the read is never cancelled.
TYPO_MARKER_WAIT_SECONDS = 0.4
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
# FIX1 B2: a typed span is a plain ASCII run with no other letter glued to either side (the display pattern)
_PLAIN_RE = re.compile(r"(?<![^\W\d_])[A-Za-z]+(?![^\W\d_])")
_BSL = chr(92)
_MARK_CHARS = (chr(0xC3), chr(0xC2), chr(0xFFFD))
_ENTITY_RE = re.compile(r"&#?[A-Za-z0-9]+;")
_ESCAPE_RE = re.compile(re.escape(_BSL) + "[A-Za-z0-9]")
# FIX1: |, U+00BB and :: (the house fold drops everything after the first of them)
_SEP_RE = re.compile("[|" + chr(0xBB) + "]|::")
# FIX2 R1: the house fold drops the trade, registered and copyright marks before it folds and cuts
_FOLD_DROPS = (chr(0x2122), chr(0xAE), chr(0xA9))
# FIX2 R1: the only ASCII characters whose NFKD form holds |, U+00BB or :
_ASCII_CUTS = str.maketrans({"|": " ", ":": " "})
# a plain ASCII token: a run of ASCII letters with no other letter glued to either side
_DISPLAY_RE = re.compile(r"(?<![^\W\d_])[A-Za-z]+(?![^\W\d_])")


def typo_correction_enabled() -> bool:
    """True iff ENABLE_TYPO_CORRECTION is truthy. Read PER CALL (the house idiom)."""
    return os.getenv(TYPO_SWITCH, "").strip().lower() in _TRUTHY


def typo_size_evidence_enabled() -> bool:
    """True iff ENABLE_TYPO_SIZE_EVIDENCE is truthy. Read PER CALL (the house idiom); INC-TYPO2 reads it
    only inside rule R3's step 7, for a side with no typed listed house, one size and no concentration."""
    return os.getenv(TYPO_SIZE_SWITCH, "").strip().lower() in _TRUTHY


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


@functools.lru_cache(maxsize=4096)
def _cuts(ch: str) -> bool:
    """FIX2 R1: a character the house fold may cut at: its lower-cased NFKD form holds |, U+00BB or :."""
    folded = unicodedata.normalize("NFKD", ch.lower())
    return "|" in folded or chr(0xBB) in folded or ":" in folded


def _unsep(text: Any) -> Any:
    """FIX1 B1, FIX2 R1: a stored brand or name with every character whose lower-cased NFKD form holds |,
    U+00BB or : replaced by a space, so that the words after a separator stay known words and neighbours
    (the house fold NFKD-folds first, so a full-width bar, a pair of full-width colons or ":", a combining
    mark and ":" cut too)."""
    if not isinstance(text, str):
        return text
    if text.isascii():
        return text.translate(_ASCII_CUTS)
    return "".join(" " if _cuts(ch) else ch for ch in text)


def _fold_view(text: str) -> str:
    """FIX2 R1: a typed side as the house fold sees it before its cut: the trade, registered and copyright
    marks dropped, lower-cased, NFKD, combining marks dropped."""
    for mark in _FOLD_DROPS:
        text = text.replace(mark, "")
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))


def _mark_after(text: str, end: int) -> bool:
    """FIX2 R5: a combining mark right after a plain span is glued to its last letter."""
    return end < len(text) and unicodedata.category(text[end]).startswith("M")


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
        self.alias_only_runs = frozenset(alias_runs - listed)  # ORCH-TYPO1-B: only an alias member
        self.listed_runs = sorted(listed | alias_runs, key=lambda t: (-len(t), t))
        self.listed_rank = {run: k for k, run in enumerate(self.listed_runs)}
        self.listed_by_first: Dict[str, List[Tuple[str, ...]]] = defaultdict(list)
        for run in self.listed_runs:
            self.listed_by_first[run[0]].append(run)
        brand_runs = set(listed)  # the listed runs plus every stored brand run: the house words
        self.prods: List[Dict[str, Any]] = []
        for row in rows:
            brand, name, conc, sizes = _row_fields(row)
            brand, name = _unsep(brand), _unsep(name)  # FIX1 B1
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
        if len(spans) != 1 or _SEP_RE.search(_fold_view(text)) or self._sv._tokens(self._ps, text).count(u) > 1:
            return "not_plain", None, None  # FIX1 B2, FIX2 R1: u stands once, as a plain Latin word
        if _mark_after(text, spans[0].end()):
            return "not_plain", None, None  # FIX2 R5: a combining mark after u is glued to it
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
            if sizes and not concs and typo_size_evidence_enabled():  # INC-TYPO2: a typed size alone
                s = next(iter(sizes))
                prods = [i for i in prods if s in self.prods[i]["sizes"]]
                if not prods:
                    return "nohouse_not_stated", None, None
                if not rest or any(self.prods[i]["core_set"] != rest | {w} or rest & self.prods[i]["own_words"]
                                   for i in prods):
                    return "nohouse_needs_conc_size", None, None  # INC-TYPO2 rule (c)
            else:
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
        alias_only = bool(named) and all(run in self.alias_only_runs for run in named)
        if (not named or alias_only) and len({self.prods[i]["group"] for i in prods}) > 1:  # STEP 9, ORCH-TYPO1-B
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
        "marker": None,          # the products marker that load read first
        "good_at": None,         # monotonic time of the last good full refresh (the 26-hour bound counts from it)
        "confirmed_at": None,    # monotonic time the memo was last confirmed current
        "job": None,             # None, "marker" or "refresh": set before the submit, cleared when the worker ends
        "failed_at": None,       # monotonic time of the last failed or overflowed refresh (FIX2 R3: the back-off)
        "warned_refresh": None,  # monotonic time of the last refresh WARNING
        "warned_age": None,      # monotonic time of the last age WARNING
        "warned_types": set(),   # exception types the hook warned about
    }


_STATE: Dict[str, Any] = _empty_state()


def _reset_for_tests() -> None:
    """Clear the memo, the job mark, the back-off and every warning memory (the executor stays)."""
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


def _read_newest(client: Any, table: str) -> Tuple[int, Optional[str]]:
    """One marker request (in the worker thread): the table's row count and its newest change time, one row
    of updated_at only. An empty table gives (0, None); a count that is not an int is a failure."""
    result = (
        client.table(table)
        .select("updated_at", count="exact")
        .order("updated_at", desc=True)
        .limit(1)
        .execute()
    )
    count = getattr(result, "count", None)
    if isinstance(count, bool) or not isinstance(count, int):
        raise ValueError("no count")
    data = getattr(result, "data", None)
    if not isinstance(data, list):
        raise ValueError("not a list")
    newest = data[0].get("updated_at") if data and isinstance(data[0], dict) else None
    return count, (None if newest is None else str(newest))


def _read_marker() -> Tuple[int, Optional[str], int, Optional[str]]:
    """The MARKER (in the worker thread): TWO one-row requests through one service-role client, no names:
    the products table's (row count, newest change time), then the variants table's (FIX2 R4, relay M)."""
    sv = _sv()
    client = _admin_client()
    if client is None:
        raise RuntimeError("no service-role client")
    return _read_newest(client, sv.SV0_PRODUCTS_TABLE) + _read_newest(client, sv.SV0_VARIANTS_TABLE)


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
        _STATE["failed_at"] = now  # FIX2 R3: no job starts for TYPO_MEMO_SECONDS
        if drop:
            for key in ("catalogue", "snapshot", "marker", "good_at", "confirmed_at"):
                _STATE[key] = None
        last = _STATE["warned_refresh"]
        warn = last is None or (now - last) >= TYPO_MEMO_SECONDS
        if warn:
            _STATE["warned_refresh"] = now
    if warn:
        logger.warning("[TYPO_MEMO] refresh failed reason=%s", reason)


def _rebuild() -> None:
    """A full refresh: the marker FIRST, then the two paged reads, the sha256 snapshot and the index build
    (only when the snapshot changed). The memo keeps the marker, its build time and, as its confirmation
    time, the time of that marker read. Never raises."""
    started = time.perf_counter()
    try:
        read_at = _monotonic()
        marker = _read_marker()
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
        _STATE["marker"] = marker
        _STATE["good_at"] = now
        _STATE["confirmed_at"] = read_at
        _STATE["failed_at"] = None
    if catalogue is not None:
        logger.info("[TYPO_MEMO] built names=%d ms=%d", len(catalogue.prods),
                    int((time.perf_counter() - started) * 1000))


def _refresh() -> None:
    """The worker body of a full refresh (a job of its own, or the tail of a marker job). Never raises;
    clears the job mark when it ends."""
    try:
        _rebuild()
    except Exception as exc:  # noqa: BLE001 - the worker never raises
        try:
            _record_failure(type(exc).__name__)
        except Exception:  # noqa: BLE001
            pass
    finally:
        with _LOCK:
            _STATE["job"] = None


def _confirm(record: Dict[str, Any]) -> None:
    """The worker body of a marker job: ONE marker read, settled with the waiting compare under the lock
    (either it sees this job's word, or this job sees its late mark). At the settle the job sets the
    compare's ANSWER (FIX2 R2), so the compare never waits for a refresh. In time and unchanged: the memo is
    confirmed. Changed, failed or late: the full refresh at once, in this worker."""
    refresh = False
    try:
        try:
            marker = _read_marker()
            with _LOCK:
                word = "confirmed" if marker == _STATE["marker"] else "changed"
        except Exception:  # noqa: BLE001 - a failed marker read
            word = "failed"
        now = _monotonic()
        with _LOCK:
            if record["late"]:
                refresh = True
            else:
                record["word"] = word
                record["done"] = True
                if word == "confirmed":
                    _STATE["confirmed_at"] = now
                else:
                    refresh = True
                try:
                    record["answer"].set_result(word)  # FIX2 R2: the compare returns now
                except Exception:  # noqa: BLE001 - an answer no compare awaits any more
                    pass
            if refresh:
                _STATE["job"] = "refresh"
    except Exception:  # noqa: BLE001 - the worker never raises
        refresh = False
    finally:
        if not refresh:
            with _LOCK:
                _STATE["job"] = None
    if refresh:
        _refresh()


def _start_refresh() -> bool:
    """Submit ONE full refresh to the module's own executor unless a job runs; never waits."""
    with _LOCK:
        if _STATE["job"] is not None:
            return False
        _STATE["job"] = "refresh"
    try:
        _executor().submit(_refresh)
        return True
    except Exception:  # noqa: BLE001 - an executor that takes no work: no refresh
        with _LOCK:
            _STATE["job"] = None
        return False


def _start_marker() -> Optional[Dict[str, Any]]:
    """Submit ONE marker job unless a job runs: its record (with the ANSWER future the job sets when it
    settles, FIX2 R2), else None."""
    record: Dict[str, Any] = {"done": False, "word": None, "late": False,
                              "answer": concurrent.futures.Future()}
    with _LOCK:
        if _STATE["job"] is not None:
            return None
        _STATE["job"] = "marker"
    try:
        _executor().submit(_confirm, record)
        return record
    except Exception:  # noqa: BLE001 - an executor that takes no work: no marker
        with _LOCK:
            _STATE["job"] = None
        return None


async def _await_marker(record: Dict[str, Any]) -> Tuple[str, int]:
    """Await the marker job's ANSWER on the loop (FIX2 R2: set at the settle, before any refresh), at most
    TYPO_MARKER_WAIT_SECONDS, cancelling neither the answer nor the job; then settle under the lock: the
    job's word, or the late mark (the job then runs the full refresh)."""
    started = time.perf_counter()
    try:
        await asyncio.wait({asyncio.wrap_future(record["answer"])}, timeout=TYPO_MARKER_WAIT_SECONDS)
    except Exception:  # noqa: BLE001 - a wait that fails is a late marker
        pass
    waited = int((time.perf_counter() - started) * 1000)
    with _LOCK:
        if record["done"]:
            return record["word"], waited
        record["late"] = True
    return "late", waited


def _warn_age(now: float) -> None:
    with _LOCK:
        last = _STATE["warned_age"]
        warn = last is None or (now - last) >= TYPO_MEMO_SECONDS
        if warn:
            _STATE["warned_age"] = now
    if warn:
        logger.warning("[TYPO_MEMO] memo past the age bound: not used")


async def _usable_memo() -> Tuple[str, Optional[Catalogue], float, str, int]:
    """(state word, the usable catalogue or None, its age in seconds, the marker word, the marker wait in
    ms). A memo corrects only when CONFIRMED CURRENT (ruling ORCH-TYPO1-B); no job starts within
    TYPO_MEMO_SECONDS of a failed or overflowed refresh (FIX2 R3)."""
    now = _monotonic()
    with _LOCK:
        catalogue, good_at = _STATE["catalogue"], _STATE["good_at"]
        confirmed_at, job = _STATE["confirmed_at"], _STATE["job"]
        failed_at = _STATE["failed_at"]
    if failed_at is not None and (now - failed_at) < TYPO_MEMO_SECONDS:
        age = max(0.0, now - good_at) if catalogue is not None and good_at is not None else 0.0
        return "backoff", None, age, "-", 0
    if catalogue is None or good_at is None:
        if job is None:
            _start_refresh()
        return "no_memo", None, 0.0, "-", 0
    age = max(0.0, now - good_at)
    if age > TYPO_MAX_AGE_SECONDS:
        _warn_age(now)
        if job is None:
            _start_refresh()
        return "too_old", None, age, "-", 0
    if confirmed_at is not None and (now - confirmed_at) < TYPO_MEMO_SECONDS:
        return "ok", catalogue, age, "-", 0
    if job is not None:
        return "busy", None, age, "-", 0
    record = _start_marker()
    if record is None:
        return "busy", None, age, "-", 0
    word, waited = await _await_marker(record)
    if word == "confirmed":
        return "ok", catalogue, age, word, waited
    return {"changed": "changed", "failed": "marker_failed"}.get(word, "late"), None, age, word, waited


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


def _apply(catalogue: Catalogue, products: Any, explicit_pair: Any):
    """Rule R3 once per side with a confirmed memo: (the pair, outcomes, fixes, names)."""
    names = len(catalogue.prods)
    if not (isinstance(products, list) and len(products) >= 2
            and isinstance(explicit_pair, (tuple, list)) and len(explicit_pair) >= 2):
        return explicit_pair, ["no_pair", "no_pair"], ["-", "-"], names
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
        return explicit_pair, outcomes, fixes, names
    return (tuple(pair) if isinstance(explicit_pair, tuple) else pair), outcomes, fixes, names


async def correct_explicit_pair(products: Any, explicit_pair: Any) -> Any:
    """The hook body (spec 3.1, ruling ORCH-TYPO1-B): rule R3 once per side on the Step-1 name (the
    sanitised text), only with a memo CONFIRMED CURRENT. A corrected side gets that one text in name and
    search_query, its category classified again, and the same text in its side of the pair; a side left
    alone keeps its dict and its raw text. Returns the pair. TOTAL: any fault restores both Step-1 dicts and
    the pair. Waits on the loop at most TYPO_MARKER_WAIT_SECONDS (a marker read), never blocking it."""
    started = time.perf_counter()
    held = _hold(products)
    marker, marker_ms = "-", 0
    try:
        state, catalogue, age, marker, marker_ms = await _usable_memo()
        if catalogue is None:
            result, outcomes, fixes, names = explicit_pair, [state, state], ["-", "-"], 0
        else:
            result, outcomes, fixes, names = _apply(catalogue, products, explicit_pair)
        age_s = int(age)
    except Exception as exc:  # noqa: BLE001 - today's dicts and pair on any fault
        _restore(products, held)
        _warn_fault(exc)
        result, outcomes, fixes, names, age_s = explicit_pair, ["fault", "fault"], ["-", "-"], 0, 0
    try:
        logger.info("[TYPO] a=%s b=%s fix_a=%s fix_b=%s names=%d age_s=%d ms=%d marker=%s marker_ms=%d",
                    outcomes[0], outcomes[1], fixes[0], fixes[1], names, age_s,
                    int((time.perf_counter() - started) * 1000), marker, marker_ms)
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
