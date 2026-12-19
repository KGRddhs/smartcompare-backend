"""IMPORT-1 step 3: pure helpers that plan an import of outside product records.

They give one stamp per shop and run (the oldest accepted time within one walk of the
shop's newest), the newest record per size and shop, the outcome of every planned
record and the counts of those outcomes, the import's own rows of earlier applies,
AFTER as the write would leave the store, a model of what the app's two readers would
lose, and the ticket over the counts the operator reads in a dry run.

Nothing here reads the store, the clock or the environment: the caller gives every
input, and a time the store reads back (with an offset) is parsed here. The
stored-price step's numbers and its own rules (the per-row test, one shop's collision
and the median) are read from that module, never copied.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Tuple

from app.services import stored_price_fallback as spf
from scripts import kb_import_categories as cat

OUTCOMES = ("known", "pair_newer", "pair_stands", "outside_walk", "offer")
COUNT_KEYS = ("d4_known", "d4_pair_newer", "d4_pair_stands", "d4_outside_walk")
D4_KEYS = (
    "d4_sizes_shop_bound",
    "d4_sizes_row_bound",
    "d4_sizes_left_feed",
    "d4_prices_far",
    "d4_sizes_collide",
    "d4_card_prices_moved",
)
#: The counts the dry ticket reads (the operator reads them before an apply).
TICKET_KEYS = (
    "accepted_a",
    "accepted_b",
    "accepted_c",
    "builder_refused",
    "d4_card_prices_moved",
    "d4_hosts_outside_bh",
    "d4_known",
    "d4_outside_walk",
    "d4_pair_newer",
    "d4_pair_stands",
    "d4_partner_records",
    "d4_prices_far",
    "d4_sizes_collide",
    "d4_sizes_left_feed",
    "d4_sizes_row_bound",
    "d4_sizes_shop_bound",
    "hosts_not_allowed",
    "hosts_outside_bh",
    "partner_records",
    "pair_newer",
    "record_known",
)
#: A staging row in one of these states has its record taken down already: the plan
#: takes the later write to remove its own offer rows before it reads the pair,
#: whatever its time (the unit that builds the write holds that with a row).
TAKEN_DOWN = ("withdrawn", "replaced")
WRITTEN = "written"
OFFER_IDS = ("offer_id_a", "offer_id_b")
#: The outcomes whose record takes its pair's own older rows out of AFTER, and those
#: whose record adds its planned rows.
REPLACES = ("pair_stands", "outside_walk", "offer")
ADDS = ("offer",)
#: The card's one row per (size, shop, market, currency).
CARD_KEY = ("variant_id", "merchant_id", "market", "observed_currency")
#: The card's own served market and currency (the card's code holds these words).
CARD_MARKET = "BH"
CARD_CURRENCY = "BHD"
#: The stored-price step's per-row test answers this word for a row that passed every
#: test before its lookup of the asked sizes; the model gives it no asked size, so a
#: row that passes answers this word (that module names no constant for it).
NO_CANDIDATE = "no_candidate"
#: The states of one shop for one size, as the stored-price step's verdict reaches them.
LEFT_FEED = "left_feed"
UNSERVED = "not_served"
COLLISION = "collision"
KEPT = "kept"
FAR = "far_price"


@dataclass(frozen=True)
class PlanRecord:
    """One accepted record as the plan reads it: its line, its digest, its shop and
    size by their ids, and its observed time (aware)."""

    line_no: int
    record_sha256: str
    merchant_id: str
    variant_id: str
    observed_at: datetime


def parse_time(value: Any) -> Optional[datetime]:
    """A time as given, or as the store reads one back (a Z or any offset), as an aware
    datetime; a naive time reads as UTC; None when it does not read."""
    if isinstance(value, datetime):
        moment = value
    elif isinstance(value, str) and value.strip():
        try:
            moment = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if moment.tzinfo is None:
        return moment.replace(tzinfo=timezone.utc)
    return moment


def _window() -> timedelta:
    """One shop's walk, as the stored-price step reads it."""
    return timedelta(seconds=spf.SV0_WALK_WINDOW_SECONDS)


def _order(record: Any) -> Tuple[datetime, str]:
    """A record's place in the staging order: its observed time, then its digest."""
    return record.observed_at, record.record_sha256


def _staged_order(row: Any) -> Optional[Tuple[datetime, str]]:
    """A staging row's place in the same order; None when it does not read."""
    seen = parse_time(row.get("observed_at"))
    sha = row.get("record_sha256")
    if seen is None or not isinstance(sha, str):
        return None
    return seen, sha


def _is_count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def shop_stamps(records: Iterable[Any]) -> Dict[str, datetime]:
    """Per merchant id, the oldest observed time within one walk of the merchant's
    newest (the walk's end included)."""
    window = _window()
    times: Dict[str, List[datetime]] = {}
    for record in records:
        times.setdefault(record.merchant_id, []).append(record.observed_at)
    out: Dict[str, datetime] = {}
    for merchant, seen in times.items():
        newest = max(seen)
        out[merchant] = min(t for t in seen if newest - t <= window)
    return out


def newest_per_pair(records: Iterable[Any]) -> Dict[Tuple[str, str], str]:
    """Per (variant id, merchant id), the digest of the newest record by observed time,
    a tie read by the larger digest."""
    best: Dict[Tuple[str, str], Any] = {}
    for record in records:
        pair = (record.variant_id, record.merchant_id)
        held = best.get(pair)
        if held is None or _order(record) > _order(held):
            best[pair] = record
    return {pair: record.record_sha256 for pair, record in best.items()}


def _own_stamps(record: Any, staged: Iterable[Any]) -> Dict[str, List[datetime]]:
    """The ids of the offer rows the write is taken to remove before it reads the
    pair, each with every stamp a staging row names it with: those a staging row of
    the pair names that wrote an offer and is either written and older than the
    record, or withdrawn or replaced already."""
    own: Dict[str, List[datetime]] = {}
    for row in staged:
        if not isinstance(row, dict):
            continue
        written = row.get("offers_written")
        stamp = parse_time(row.get("offer_stamp"))
        if not _is_count(written) or written < 1 or stamp is None:
            continue
        state = row.get("write_state")
        place = _staged_order(row)
        older = state == WRITTEN and place is not None and place < _order(record)
        if not (older or state in TAKEN_DOWN):
            continue
        for key in OFFER_IDS:
            oid = row.get(key)
            if isinstance(oid, str) and oid:
                own.setdefault(oid, []).append(stamp)
    return own


def _is_own(row: Any, own: Mapping[str, List[datetime]]) -> bool:
    """An offer row is the import's own when own names its id, its last_seen is one of
    that id's stamps as a parsed time (never as text) and its rung is the import's."""
    oid = row.get("id")
    if not isinstance(oid, str) or oid not in own:
        return False
    seen = parse_time(row.get("last_seen"))
    return seen in own[oid] and row.get("evidence_rung") == cat.IMPORT_RUNG


def _stands(record: Any, rows: Iterable[Any], staged: Iterable[Any]) -> bool:
    """True when an offer row of the pair stands that the write does not take out
    first: a house row of any age, or an own row a house writer observed again."""
    own = _own_stamps(record, staged)
    for row in rows:
        if not isinstance(row, dict) or not _is_own(row, own):
            return True
    return False


def _staged_after(record: Any, newest: Any) -> bool:
    """True when the pair's newest staged record is at or after the record, or when it
    is given and does not read: not a row, or its time or its digest does not read
    (fail closed)."""
    if newest is None:
        return False
    if not isinstance(newest, dict):
        return True
    place = _staged_order(newest)
    return place is None or place >= _order(record)


def plan_outcomes(
    records: Iterable[Any],
    *,
    known: Iterable[str],
    staged_newest: Mapping[Tuple[str, str], Any],
    pair_rows: Mapping[Tuple[str, str], Iterable[Any]],
    staging_rows: Mapping[Tuple[str, str], Iterable[Any]],
) -> Dict[str, str]:
    """The outcome of every record by its digest, tested in the order of OUTCOMES:
    known (staged before), pair_newer (a staged record of its pair at or after it, or
    one whose time or digest does not read, or a newer record of its pair in the same
    file), pair_stands (an offer row of its pair stands that the write does not take
    out first), outside_walk (older than its shop's stamp), offer. The reads of a pair
    are keyed by (variant id, merchant id); each pair's rows are read once, so they
    may be given as iterables that can be read once.
    """
    records = list(records)
    known = frozenset(known)
    pair_rows = {pair: list(rows) for pair, rows in pair_rows.items()}
    staging_rows = {pair: list(rows) for pair, rows in staging_rows.items()}
    stamps = shop_stamps(records)
    newest = newest_per_pair(records)
    out: Dict[str, str] = {}
    for record in records:
        pair = (record.variant_id, record.merchant_id)
        newer = _staged_after(record, staged_newest.get(pair))
        in_file = newest[pair] != record.record_sha256
        rows, staged = pair_rows.get(pair, ()), staging_rows.get(pair, ())
        stands = _stands(record, rows, staged)
        if record.record_sha256 in known:
            outcome = "known"
        elif newer or in_file:
            outcome = "pair_newer"
        elif stands:
            outcome = "pair_stands"
        elif record.observed_at < stamps[record.merchant_id]:
            outcome = "outside_walk"
        else:
            outcome = "offer"
        out[record.record_sha256] = outcome
    return out


def outcome_counts(outcomes: Mapping[str, str]) -> Dict[str, int]:
    """The four outcome counts of a plan, every key given (zeros included)."""
    counts = dict.fromkeys(COUNT_KEYS, 0)
    for outcome in outcomes.values():
        key = "d4_" + str(outcome)
        if key in counts:
            counts[key] += 1
    return counts


def dry_ticket(file_sha256: str, counts: Mapping[str, Any]) -> int:
    """The integer of the first 12 hex of sha256 over "d4", the file's digest and one
    sorted line of the ticket's counts, joined by line breaks. Every count of
    TICKET_KEYS is read: a missing one raises KeyError, one that is not a plain integer
    (a bool, a float, a text) raises ValueError naming its key; a count outside
    TICKET_KEYS is not read."""
    parts = []
    for key in sorted(TICKET_KEYS):
        value = counts[key]
        if not _is_count(value):
            raise ValueError("the count %s is not a plain integer" % key)
        parts.append("%s=%d" % (key, value))
    text = "\n".join(("d4", file_sha256, " ".join(parts)))
    return int(hashlib.sha256(text.encode("ascii")).hexdigest()[:12], 16)


# ------------------------------------------------------------- own rows and AFTER


def own_row_ids(rows: Iterable[Any], staged: Iterable[Any]) -> List[str]:
    """The ids of the offer rows that are the import's own: a staging row that wrote an
    offer (offers_written at least 1, an offer_stamp that reads) names the id in one of
    its two id fields, the row's last_seen equals that stamp as a parsed time (never as
    text) and its rung is the import's. A row a house writer observed again (its time
    or its rung moved) is not own."""
    stamps: Dict[str, List[datetime]] = {}
    for row in staged:
        if not isinstance(row, dict):
            continue
        written = row.get("offers_written")
        stamp = parse_time(row.get("offer_stamp"))
        if not _is_count(written) or written < 1 or stamp is None:
            continue
        for key in OFFER_IDS:
            oid = row.get(key)
            if isinstance(oid, str) and oid:
                stamps.setdefault(oid, []).append(stamp)
    out: List[str] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        oid = row.get("id")
        if not isinstance(oid, str) or oid not in stamps:
            continue
        seen = parse_time(row.get("last_seen"))
        if seen in stamps[oid] and row.get("evidence_rung") == cat.IMPORT_RUNG:
            out.append(oid)
    return out


def _of_pair(row: Any, pair: Tuple[str, str]) -> bool:
    if not isinstance(row, dict):
        return False
    return (row.get("variant_id"), row.get("merchant_id")) == pair


def after_rows(
    before: Iterable[Any],
    *,
    records: Iterable[Any],
    outcomes: Mapping[str, str],
    staging_rows: Mapping[Tuple[str, str], Iterable[Any]],
    new_rows: Mapping[str, Iterable[Any]],
) -> List[Any]:
    """AFTER as the write would leave the store: BEFORE without the own older rows of
    the pair of every record whose outcome is pair_stands, outside_walk or offer (told
    as the pair read tells them), plus the planned rows of every record whose outcome
    is offer (new_rows by the record's digest: rows the caller forms, each with an id
    no row of BEFORE holds and its last_seen as text). A record that is known or
    pair_newer takes nothing out and adds nothing. A planned row that is not a
    mapping, an offer record without planned rows, and a planned row whose id stands
    in BEFORE or is given twice each raise ValueError."""
    before = list(before)
    staging_rows = {pair: list(rows) for pair, rows in staging_rows.items()}
    gone = set()
    added: List[Any] = []
    for record in records:
        outcome = outcomes.get(record.record_sha256)
        pair = (record.variant_id, record.merchant_id)
        if outcome in REPLACES:
            own = _own_stamps(record, staging_rows.get(pair, ()))
            for index, row in enumerate(before):
                if _of_pair(row, pair) and _is_own(row, own):
                    gone.add(index)
        if outcome in ADDS:
            if record.record_sha256 not in new_rows:
                raise ValueError("an offer record has no planned rows")
            added.extend(new_rows[record.record_sha256])
    taken = {row.get("id") for row in before if isinstance(row, dict)}
    for row in added:
        if not isinstance(row, dict):
            raise ValueError("a planned row is not a mapping")
        oid = row.get("id")
        if oid in taken:
            raise ValueError("a planned row's id stands in BEFORE or is given twice")
        taken.add(oid)
    kept = [row for index, row in enumerate(before) if index not in gone]
    return kept + added


# ------------------------------------------------------------------- the readers' model


def _text_time(value: Any) -> Optional[datetime]:
    """A time the readers read: text only (a Z or any offset); None otherwise."""
    return parse_time(value) if isinstance(value, str) else None


def _checked(rows: Iterable[Any]) -> List[Any]:
    """The rows as a list; a row whose last_seen is given and is not text raises
    ValueError (the message names the type only)."""
    out = list(rows)
    for row in out:
        seen = row.get("last_seen") if isinstance(row, dict) else None
        if seen is not None and not isinstance(seen, str):
            kind = type(seen).__name__
            raise ValueError("a row's last_seen is a %s, not text" % kind)
    return out


def _floor(now: datetime) -> Optional[datetime]:
    """The stored-price step's lookback floor, as its own text of it reads (cut to the
    whole second)."""
    since = now - timedelta(days=spf.SV0_OFFER_LOOKBACK_DAYS)
    return spf._ts(spf._iso_z(since))


def _by_size(rows: List[Any], floor: Any) -> Dict[str, Dict[str, List[Any]]]:
    """The rows seen at or after floor as the stored-price step parses them, per size
    and shop."""
    out: Dict[str, Dict[str, List[Any]]] = {}
    for row in rows:
        offer = spf._parse_offer(row)
        if offer is None or offer["seen"] is None or offer["seen"] < floor:
            continue
        by_host = out.setdefault(offer["variant_id"], {})
        by_host.setdefault(offer["host"], []).append(offer)
    return out


def _row_counts(rows: List[Any], floor: Any) -> Dict[str, int]:
    """Per size, the rows the stored-price step's read returns: every row whose
    last_seen reads and is at or after floor (a row its parser drops included)."""
    out: Dict[str, int] = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("variant_id"), str):
            continue
        seen = spf._ts(row.get("last_seen"))
        if seen is not None and seen >= floor:
            out[row["variant_id"]] = out.get(row["variant_id"], 0) + 1
    return out


def _newest_after(
    newest: Mapping[str, Optional[datetime]],
    after: List[Any],
    planned: Any,
) -> Dict[str, Optional[datetime]]:
    """Each shop's newest after: the later of its newest before and its newest planned
    row in AFTER (a shop that gains no planned row keeps its time)."""
    out = dict(newest)
    for row in after:
        if not isinstance(row, dict) or row.get("id") not in planned:
            continue
        host, seen = row.get("merchant_id"), spf._ts(row.get("last_seen"))
        if not isinstance(host, str) or seen is None:
            continue
        held = out.get(host)
        if held is None or seen > held:
            out[host] = seen
    return out


def _passes(offer: Any, shop: Any, dh: Any, ctx: Any, serve: bool) -> bool:
    """The stored-price step's own per-row test, up to its lookup of the asked sizes."""
    return spf._offer_reason(None, dh, offer, shop, ctx, serve) == NO_CANDIDATE


def _far(amount: float, pool: Mapping[str, float]) -> bool:
    """The stored-price step's far test of one kept shop's amount against the pool."""
    ratio = spf.SV0_FAR_RATIO
    if len(pool) == 2:
        low, high = sorted(pool.values())
        return high > ratio * low
    if len(pool) >= 3:
        middle = spf._median(list(pool.values()))
        share = amount / middle if middle > 0 else float("inf")
        return share > ratio or share < 1.0 / ratio
    return False


def _states(
    by_host: Mapping[str, List[Any]],
    newest: Mapping[str, Optional[datetime]],
    shops: Mapping[str, Any],
    dh: Any,
    ctx: Dict[str, Any],
) -> Dict[str, str]:
    """Each shop's state for one size, in the stored-price step's own order (its offer
    verdict): left_feed, not served, collision, kept, or far_price for a kept shop that
    fails the far test against the pool."""
    window = _window()
    pool: Dict[str, Any] = {}
    kept: Dict[str, Any] = {}
    state: Dict[str, str] = {}
    for host in sorted(by_host):
        shop = shops.get(host)
        readable = [o for o in by_host[host] if o["seen"] is not None]
        if not readable:
            state[host] = UNSERVED
            continue
        walk_newest = max(o["seen"] for o in readable)
        walk = [o for o in readable if o["seen"] >= walk_newest - window]
        loose = [o for o in walk if _passes(o, shop, dh, ctx, False)]
        if loose:
            held, _why = spf._collision(loose)
            if held is not None:
                pool[host] = held
        shop_newest = newest.get(host)
        if shop_newest is None or (shop_newest - walk_newest) > window:
            state[host] = LEFT_FEED
            continue
        strict = [o for o in walk if _passes(o, shop, dh, ctx, True)]
        if not strict:
            state[host] = UNSERVED
            continue
        held, _why = spf._collision(strict)
        if held is None:
            state[host] = COLLISION
            continue
        if host not in pool or pool[host]["amount"] != held["amount"]:
            state[host] = COLLISION
            continue
        kept[host] = held
        state[host] = KEPT
    amounts = {host: o["amount"] for host, o in pool.items()}
    for host in sorted(kept):
        if _far(kept[host]["amount"], amounts):
            state[host] = FAR
    return state


def _house(offers: List[Any], planned: Any, own: Any) -> bool:
    """A (shop, size) pair holds a house row: one that is neither planned nor own."""
    return any(o["id"] not in planned and o["id"] not in own for o in offers)


def _positive(value: Any) -> Optional[float]:
    """An amount (a number or its text) as a positive finite number, else None."""
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and number > 0 else None


def _desc(moment: Optional[datetime]) -> Tuple[bool, float]:
    """A time's place in a descending order in which a NULL comes first."""
    return moment is None, moment.timestamp() if moment is not None else 0.0


def _card_rank(row: Any) -> Tuple[Any, ...]:
    """A row's place among the rows of its key in the card's order (the largest is
    the card's): last_seen newest, then a NULL list_vs_sale, then 'sale', then the
    rest, then captured_at newest, then the larger id."""
    seen = _text_time(row.get("last_seen"))
    captured = parse_time(row.get("captured_at"))
    kind = row.get("list_vs_sale")
    sale = 2 if kind is None else int(kind == "sale")
    return _desc(seen), sale, _desc(captured), str(row.get("id") or "")


def _card_shows(
    row: Any,
    now: datetime,
    fresh: timedelta,
    skew: timedelta,
    source_allowed: Callable[[Any], bool],
) -> Optional[Tuple[float, float, str]]:
    """The card's place of a row it shows fresh (newest, then lowest amount, then the
    size's id), or None: the card's market and currency, a positive amount, not out
    of stock, an allowed address, last_seen not beyond now plus the skew and within
    the fresh window."""
    seen = _text_time(row.get("last_seen"))
    if seen is not None and seen > now + skew:
        seen = None
    amount = _positive(row.get("amount"))
    if row.get("market") != CARD_MARKET:
        return None
    if row.get("observed_currency") != CARD_CURRENCY:
        return None
    if amount is None or row.get("in_stock") is False or seen is None:
        return None
    if not source_allowed(row.get("canonical_url")):
        return None
    if now - seen > fresh:
        return None
    return -seen.timestamp(), amount, str(row.get("variant_id") or "")


def _of_sizes(row: Any, vids: Any) -> bool:
    return isinstance(row, dict) and row.get("variant_id") in vids


def _card_price(
    rows: List[Any],
    now: datetime,
    fresh: timedelta,
    skew: timedelta,
    source_allowed: Callable[[Any], bool],
) -> Optional[str]:
    """The id of the row whose price the product card shows: per (size, shop, market,
    currency) the first row in the card's order; those rows in the card's order of
    keys; of those it shows, the first by its own sort (a tie keeps the card's
    order)."""
    first: Dict[Tuple[str, ...], Any] = {}
    for row in rows:
        key = tuple(str(row.get(name)) for name in CARD_KEY)
        if key not in first or _card_rank(row) > _card_rank(first[key]):
            first[key] = row
    shown = []
    for key in sorted(first):
        place = _card_shows(first[key], now, fresh, skew, source_allowed)
        if place is not None:
            shown.append((place, first[key]))
    shown.sort(key=lambda item: item[0])
    return str(shown[0][1].get("id") or "") if shown else None


def d4_model_counts(
    before: Iterable[Any],
    after: Iterable[Any],
    *,
    now: datetime,
    shop_newest: Mapping[str, Any],
    planned: Iterable[str],
    own: Iterable[str],
    products: Mapping[str, Iterable[str]],
    shops: Mapping[str, Any],
    dh: Any,
    card_fresh: timedelta,
    card_skew: timedelta,
    source_allowed: Callable[[Any], bool],
) -> Dict[str, int]:
    """The six counts of what the app's two readers would lose, BEFORE (the snapshot)
    against AFTER (as after_rows builds it), per size (one variant id).

    planned holds AFTER's import row ids and own BEFORE's own row ids (own_row_ids); a
    house row is a row of BEFORE that is neither. shop_newest gives each shop's newest
    last_seen before (any size, any age); after, a shop's newest is the later of that
    and its newest planned row. shops gives each shop's facts as the stored-price step
    reads them, and dh is that step's host helper: each row runs through that step's
    own per-row test with no asked size, and a row that answers NO_CANDIDATE passes.
    A shop's state for one size follows that step's verdict: its walk, its pool row,
    the shop-left rule, its served rows, the collision rule, the far test.

    That step tests its row bound first, then its shop bound, and judges a size's
    shops only when both pass. A size it refuses before counts nowhere: it has nothing
    to lose. d4_sizes_row_bound, d4_sizes_shop_bound: sizes that pass both bounds
    before and that the row bound, or else the shop bound, refuses after (every row
    whose last_seen reads, and the shops of the parsed rows, at or after the lookback
    floor cut to the whole second). The three state counts read the sizes that pass
    both bounds before and after: d4_sizes_left_feed: house (shop, size) pairs that
    are not left_feed before and are after; d4_prices_far: house (size, shop) pairs
    kept before and far_price after; d4_sizes_collide: sizes with a shop in collision
    after and none before;
    d4_card_prices_moved: products whose card price comes from a planned row after
    and from a house row or none before. The card reads its own rules: card_fresh is
    its fresh window, card_skew its future skew, source_allowed its address test.

    A row whose last_seen is given and is not text raises ValueError.

    Limits: (i) a size is one variant id, so an ask that reads two variant ids
    together meets the two bounds earlier than the model says; (ii) the stored-price
    step's market-bound switch is not modelled (every shop counts against the bound);
    (iii) the tests that read a user's ask (the address, the brand in the title, a
    short name, the live shop of the same ask, the title's size, the display check)
    are not modelled; (iv) the card's as-of price for an older row is not modelled: a
    product whose card showed a house row as-of counts as moved; (v) a shop's newest
    time is never taken lower after than before; (vi) the card's fresh window is given
    by the caller, and the web service's own setting may differ from it; (vii) the
    left-behind and far counts are per house shop of a size and the collision count
    is per size at any shop, none per answer served: where another shop still serves
    the size, a counted pair moves no answer; (viii) an
    exact tie of two shops on time, amount and size is read in plain character order,
    and the store's own text order may differ.
    """
    before, after = _checked(before), _checked(after)
    planned, own = frozenset(planned), frozenset(own)
    floor = _floor(now)
    ctx: Dict[str, Any] = {"now": now, "rows_by_variant": {}}
    newest_was = {host: parse_time(seen) for host, seen in shop_newest.items()}
    newest_will = _newest_after(newest_was, after, planned)
    old, new = _by_size(before, floor), _by_size(after, floor)
    rows_old, rows_new = _row_counts(before, floor), _row_counts(after, floor)
    bound = spf.SV0_MAX_SHOPS
    limit = spf.SV0_OFFER_ROWS_LIMIT
    counts = dict.fromkeys(D4_KEYS, 0)
    for vid in sorted(set(old) | set(new) | set(rows_old) | set(rows_new)):
        was, will = old.get(vid, {}), new.get(vid, {})
        shops_was, shops_will = len(was), len(will)
        rows_was, rows_will = rows_old.get(vid, 0), rows_new.get(vid, 0)
        # That step tests its row bound first, then its shop bound, and judges a
        # size's shops only when both pass: a size it refuses before has nothing to
        # lose, and a size it refuses after counts once, under the bound that
        # refuses it.
        if rows_was >= limit or shops_was > bound:
            continue
        if rows_will >= limit:
            counts["d4_sizes_row_bound"] += 1
            continue
        if shops_will > bound:
            counts["d4_sizes_shop_bound"] += 1
            continue
        st_was = _states(was, newest_was, shops, dh, ctx)
        st_will = _states(will, newest_will, shops, dh, ctx)
        for host in sorted(was):
            if not _house(was[host], planned, own):
                continue
            if st_was.get(host) != LEFT_FEED and st_will.get(host) == LEFT_FEED:
                counts["d4_sizes_left_feed"] += 1
            if st_was.get(host) == KEPT and st_will.get(host) == FAR:
                counts["d4_prices_far"] += 1
        if COLLISION in st_will.values() and COLLISION not in st_was.values():
            counts["d4_sizes_collide"] += 1
    for pid in sorted(products):
        vids = {vid for vid in products[pid] if isinstance(vid, str)}
        card_was = [r for r in before if _of_sizes(r, vids)]
        card_will = [r for r in after if _of_sizes(r, vids)]
        was_id = _card_price(card_was, now, card_fresh, card_skew, source_allowed)
        will_id = _card_price(card_will, now, card_fresh, card_skew, source_allowed)
        house_was = was_id is None or (was_id not in planned and was_id not in own)
        if will_id is not None and will_id in planned and house_was:
            counts["d4_card_prices_moved"] += 1
    return counts
