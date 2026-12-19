"""IMPORT-1 step 3: the plan module (scripts/kb_import_plan.py).

Pure helpers that plan an import (one stamp per shop and run, the newest record per
size and shop, the outcome of each planned record), the rows the import's own earlier
writes left (own rows) and AFTER as the write would leave it, the model of what the
app's two readers would lose, and the ticket over the counts an operator reads before
an apply.

RED rows (pNN) fail at base on an AssertionError inside their body: the module is
reached through _plan() (find_spec plus an assertion) and every name of it through
_name(). CONTROL rows (qNN) hold at base and after.

A record's outcome is tested in this order: known (staged before), pair_newer (a
staged record of its size and shop at or after it, or one whose time or digest does
not read, or a newer record of the same size and shop in the same file), pair_stands
(an offer row of its size and shop stands that is not one of the import's own rows
that the write takes out first), outside_walk (older than its shop's stamp), offer.
An own row is one whose id is named by a staging row of the pair, whose last_seen
equals that staging row's offer stamp as a parsed time (never as text; the store reads
a time back with an offset) and whose rung is the import's rung.

The model's six counts (p17 to p22): in each row's invented world exactly one size
crosses one rule, so that count is 1 and every other is 0. The equality rows (p23 to
p28) run the readers' own code on invented stores, world by world, before and after
the planned rows: the stored-price step's whole lookup through the harness of its own
offer test (copied, its seams replaced by monkeypatch inside the row), and the card's
classify on a card built in the row by the card's SQL order; the model's count equals
the number of invented slots whose answer moved. Those six rows and q04 load the
app's other modules inside their bodies; every other row loads only the plan module
(and through it the stored-price module and the categories script) or the
stored-price module itself.

Every host is invented under example.test; every digest is a run of one hex character.
No row builds a store client, sends a request or reads the real environment.
Hygiene: pure ASCII; LF in the repository.
"""

from __future__ import annotations

import ast
import asyncio
import copy
import hashlib
import importlib
import importlib.util
import logging
import re
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLAN = "scripts.kb_import_plan"
PLAN_REL = "scripts/kb_import_plan.py"
SPF = "app.services.stored_price_fallback"
SPF_REL = "app/services/stored_price_fallback.py"
JW_REL = "app/services/jsonld_widen.py"
CHECKED_REL = (
    "scripts/kb_import_judge.py",
    "scripts/kb_import_categories.py",
    "app/services/robots_linear.py",
)
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
SECOND = timedelta(seconds=1)
MINUTE = timedelta(minutes=1)
HOUR = timedelta(hours=1)
DAY = timedelta(days=1)
SHOP_A = "shop-a.example.test"
SHOP_B = "shop-b.example.test"
SHOP_C = "shop-c.example.test"
SHOP_D = "shop-d.example.test"
PAIR = ("v1", SHOP_A)
RUNG = "expected_missing"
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
PLAN_IMPORTS = (
    "__future__",
    "collections",
    "dataclasses",
    "datetime",
    "decimal",
    "hashlib",
    "math",
    "typing",
    "app.services.stored_price_fallback",
    "scripts.kb_import_categories",
    "scripts.kb_import_record",
)
SV0_USED = (
    "SV0_WALK_WINDOW_SECONDS",
    "SV0_MAX_AGE_SECONDS",
    "SV0_MAX_SHOPS",
    "SV0_OFFER_ROWS_LIMIT",
    "SV0_OFFER_LOOKBACK_DAYS",
    "SV0_FAR_RATIO",
)
STORE_ATTRS = ("table", "rpc", "storage", "from_", "execute")
NETWORK_ROOTS = (
    "socket",
    "ssl",
    "http",
    "urllib",
    "httpx",
    "requests",
    "aiohttp",
    "supabase",
    "postgrest",
    "storage3",
    "subprocess",
    "asyncio",
    "threading",
)
ENV_NAMES = ("environ", "getenv", "putenv", "unsetenv")
CLOCK_NAMES = ("now", "utcnow", "today", "time", "monotonic", "perf_counter")
DYNAMIC_NAMES = (
    "__import__",
    "eval",
    "exec",
    "importlib",
    "globals",
    "vars",
    "__builtins__",
)
# The shared rules loop's file as it stands at base: its imported modules (read as
# _imported reads them) and its count of environment names.
JW_IMPORTS = (
    "__future__",
    "app.services.deny_hosts",
    "app.services.robots_eval",
    "datetime",
    "ipaddress",
    "math",
    "os",
    "re",
    "typing",
    "urllib.parse",
)
JW_ENV_NAMES = 2


def _plan():
    found = importlib.util.find_spec(PLAN) is not None
    assert found, "scripts.kb_import_plan does not exist (step 3 not built)"
    return importlib.import_module(PLAN)


def _name(name):
    mod = _plan()
    assert hasattr(mod, name), "kb_import_plan.%s is missing (step 3 not built)" % name
    return getattr(mod, name)


def _spf():
    return importlib.import_module(SPF)


def _sha(ch):
    return ch * 64


def _text(moment):
    """A time as the store reads it back: an offset, never a Z."""
    return moment.isoformat()


def _rec(line_no, ch, at, merchant=SHOP_A, variant="v1"):
    record = _name("PlanRecord")
    return record(
        line_no=line_no,
        record_sha256=_sha(ch),
        merchant_id=merchant,
        variant_id=variant,
        observed_at=at,
    )


def _staged(ch, at, ids, stamp, state="written"):
    """A staging row of the pair as the plan's read gives it."""
    ids = tuple(ids) + (None, None)
    return {
        "record_sha256": _sha(ch),
        "observed_at": _text(at),
        "write_state": state,
        "offers_written": len([i for i in ids[:2] if i]),
        "offer_id_a": ids[0],
        "offer_id_b": ids[1],
        "offer_stamp": _text(stamp) if stamp is not None else None,
    }


def _offer(oid, seen, rung=RUNG):
    """An offer row of the pair as the pair read gives it."""
    return {"id": oid, "last_seen": _text(seen), "evidence_rung": rung}


def _newest(ch, at):
    """The staging read of the pair's newest written record."""
    return {"record_sha256": _sha(ch), "observed_at": _text(at)}


def _outcomes(records, known=(), newest=None, rows=None, staging=None):
    plan_outcomes = _name("plan_outcomes")
    got = plan_outcomes(
        records,
        known=frozenset(known),
        staged_newest=dict(newest or {}),
        pair_rows=dict(rows or {}),
        staging_rows=dict(staging or {}),
    )
    return dict(got)


def _tree(rel):
    path = ROOT / rel
    assert path.is_file(), "%s is missing" % rel
    data = path.read_bytes().replace(b"\r\n", b"\n")
    return ast.parse(data.decode("utf-8"))


def _imported(tree):
    """Every module a node imports; a from-import of a package's module in full."""
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out.extend(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = ("." * node.level) + (node.module or "")
            if base in ("app", "app.services", "scripts"):
                out.extend(base + "." + a.name for a in node.names)
            else:
                out.append(base)
    return out


def _word(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.alias):
        return node.name.split(".")[-1]
    return None


def _number(node):
    """The value of a numeric literal or of a product or sum of them, else None."""
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Mult, ast.Add)):
        left, right = _number(node.left), _number(node.right)
        if left is None or right is None:
            return None
        return left * right if isinstance(node.op, ast.Mult) else left + right
    return None


def _ticket_model(file_sha, counts):
    keys = sorted(TICKET_KEYS)
    line = " ".join("%s=%d" % (key, int(counts.get(key, 0))) for key in keys)
    text = "\n".join(("d4", file_sha, line))
    digest = hashlib.sha256(text.encode("ascii")).hexdigest()
    return int(digest[:12], 16)


# ---------------------------------------------------------------------------------
# p01: the plan module is pure (no store, no request, no environment, no clock)
# ---------------------------------------------------------------------------------


def test_import1_plan_p01_module_is_pure():
    """RED: the plan module exists and, by an ast walk, imports only the modules of
    PLAN_IMPORTS, names no environment read, calls no clock, names no store call
    (table, rpc, storage, from_, execute) and holds no dynamic import; it is ASCII,
    holds no lone CR (a checkout's CR LF is folded first) and ends with one final
    newline."""
    _plan()
    tree = _tree(PLAN_REL)
    outside = sorted({m for m in _imported(tree) if m not in PLAN_IMPORTS})
    assert not outside, "imports outside the list: %s" % ", ".join(outside)
    for node in ast.walk(tree):
        line = getattr(node, "lineno", 0)
        word = _word(node)
        assert word not in ENV_NAMES, "an environment read at line %d" % line
        assert word not in DYNAMIC_NAMES, "an import at run time at line %d" % line
        if isinstance(node, ast.Attribute):
            assert node.attr not in STORE_ATTRS, "a store call at line %d" % line
        if isinstance(node, ast.Call):
            assert _word(node.func) not in CLOCK_NAMES, "a clock at line %d" % line
    data = (ROOT / PLAN_REL).read_bytes().replace(b"\r\n", b"\n")
    assert all(b < 128 for b in data), "the plan module is not ASCII"
    assert b"\r" not in data, "the plan module holds a lone CR"
    final = data.endswith(b"\n") and not data.endswith(b"\n\n")
    assert final, "the plan module wants one final newline"


# ---------------------------------------------------------------------------------
# p02, p03: one stamp per shop; the newest record per size and shop
# ---------------------------------------------------------------------------------


def test_import1_plan_p02_one_stamp_per_shop():
    """RED: a shop's stamp is the oldest accepted time within the walk window of its
    newest one (the window's end included); every shop has its own; no record, no
    stamp."""
    stamps = _name("shop_stamps")
    window = timedelta(seconds=_spf().SV0_WALK_WINDOW_SECONDS)
    t = NOW
    records = [
        _rec(1, "a", t),
        _rec(2, "b", t - 2 * HOUR, variant="v2"),
        _rec(3, "c", t - 7 * HOUR, variant="v3"),
        _rec(4, "d", t - 30 * HOUR, merchant=SHOP_B),
    ]
    want = {SHOP_A: t - 2 * HOUR, SHOP_B: t - 30 * HOUR}
    assert dict(stamps(records)) == want, "one stamp per shop"
    assert dict(stamps(list(reversed(records)))) == want, "in any order"
    edge = [_rec(1, "a", t), _rec(2, "b", t - window, variant="v2")]
    assert dict(stamps(edge)) == {SHOP_A: t - window}, "the window's end is inside"
    past = [_rec(1, "a", t), _rec(2, "b", t - window - SECOND, variant="v2")]
    assert dict(stamps(past)) == {SHOP_A: t}, "a second past the window is outside"
    assert dict(stamps([])) == {}, "no record, no stamp"


def test_import1_plan_p03_newest_record_per_pair():
    """RED: per (variant id, merchant id) the newest record by observed time, then by
    digest."""
    newest = _name("newest_per_pair")
    t = NOW
    records = [
        _rec(1, "a", t - HOUR),
        _rec(2, "b", t),
        _rec(3, "c", t - 3 * HOUR, merchant=SHOP_B),
        _rec(4, "e", t),
        _rec(5, "d", t, variant="v2"),
    ]
    want = {
        ("v1", SHOP_A): _sha("e"),
        ("v1", SHOP_B): _sha("c"),
        ("v2", SHOP_A): _sha("d"),
    }
    assert dict(newest(records)) == want, "the newest per pair, a tie read by digest"
    assert dict(newest(list(reversed(records)))) == want, "in any order"


# ---------------------------------------------------------------------------------
# p04 to p13: the outcome of each planned record
# ---------------------------------------------------------------------------------


def test_import1_plan_p04_walk_and_outcome_words():
    """RED: three records of one shop at T, T-2h and T-7h, each its own size: two get
    an offer, the one before the walk is outside_walk; the module's outcome words are
    the five, in their order."""
    assert tuple(_name("OUTCOMES")) == OUTCOMES, "the outcome words and their order"
    t = NOW
    records = [
        _rec(1, "a", t),
        _rec(2, "b", t - 2 * HOUR, variant="v2"),
        _rec(3, "c", t - 7 * HOUR, variant="v3"),
    ]
    want = {_sha("a"): "offer", _sha("b"): "offer", _sha("c"): "outside_walk"}
    assert _outcomes(records) == want, "the walk"


def test_import1_plan_p05_known_comes_first():
    """RED: a record staged before is known, whatever else stands for its pair; a
    record whose pair has a newer staged record and a house row is pair_newer; a
    record before its shop's walk whose pair has a house row is pair_stands."""
    t = NOW
    newest = {PAIR: _newest("b", t + HOUR)}
    rows = {PAIR: [_offer("h-1", t - DAY, rung="operator")]}
    got = _outcomes([_rec(1, "a", t)], known=[_sha("a")], newest=newest, rows=rows)
    assert got == {_sha("a"): "known"}, "known before pair_newer and pair_stands"
    got = _outcomes([_rec(1, "a", t)], newest=newest, rows=rows)
    assert got == {_sha("a"): "pair_newer"}, "pair_newer before pair_stands"
    records = [_rec(1, "c", t, variant="v2"), _rec(2, "d", t - 7 * HOUR)]
    got = _outcomes(records, rows=rows)
    want = {_sha("c"): "offer", _sha("d"): "pair_stands"}
    assert got == want, "pair_stands before outside_walk"


def test_import1_plan_p06_pair_newer_by_the_staged_newest():
    """RED: the pair's newest staged record at or after the record makes it
    pair_newer (at the same time the larger digest is after); an older one leaves it
    an offer."""
    t = NOW
    records = [_rec(1, "c", t)]
    cases = (
        (_newest("b", t + HOUR), "pair_newer"),
        (_newest("d", t), "pair_newer"),
        (_newest("b", t), "offer"),
        (_newest("b", t - HOUR), "offer"),
    )
    for i, (row, want) in enumerate(cases):
        got = _outcomes(records, newest={PAIR: row})
        assert got == {_sha("c"): want}, "staged newest case %d" % i


def test_import1_plan_p07_house_row_of_any_age_stands():
    """RED: a house row of the pair, forty days old, makes the record pair_stands;
    a row of another size does not."""
    t = NOW
    house = [_offer("h-1", t - 40 * DAY, rung="operator")]
    got = _outcomes([_rec(1, "a", t)], rows={PAIR: house})
    assert got == {_sha("a"): "pair_stands"}, "a house row of any age"
    other = _outcomes([_rec(1, "a", t)], rows={("v9", SHOP_A): house})
    assert other == {_sha("a"): "offer"}, "a row of another size is not the pair's"


def test_import1_plan_p08_reimport_keeps_the_pair_row():
    """RED: a pair whose only row is the import's own older row (its stamp read back
    with an offset) and a newer record: the own row is taken out first, so the record
    gets an offer; the stamp is compared as a parsed time, never as text."""
    t = NOW
    s0 = t - DAY + timedelta(microseconds=123456)
    staging = {PAIR: [_staged("f", t - DAY, ("o-0",), s0)]}
    rows = {PAIR: [_offer("o-0", s0)]}
    got = _outcomes([_rec(1, "a", t)], rows=rows, staging=staging)
    assert got == {_sha("a"): "offer"}, "own older row left out of the pair read"
    east = s0.astimezone(timezone(timedelta(hours=3))).isoformat()
    shifted = {PAIR: [{"id": "o-0", "last_seen": east, "evidence_rung": RUNG}]}
    got = _outcomes([_rec(1, "a", t)], rows=shifted, staging=staging)
    assert got == {_sha("a"): "offer"}, "the same instant written with another offset"


def test_import1_plan_p09_reobserved_own_row_is_the_house_row():
    """RED: the own row's last_seen moved (a house writer observed it again): it is
    not own any more, so the record is pair_stands."""
    t = NOW
    s0 = t - DAY
    staging = {PAIR: [_staged("f", t - DAY, ("o-0",), s0)]}
    rows = {PAIR: [_offer("o-0", s0 + HOUR)]}
    got = _outcomes([_rec(1, "a", t)], rows=rows, staging=staging)
    assert got == {_sha("a"): "pair_stands"}, "an own id with another stamp"


def test_import1_plan_p10_own_row_beside_a_house_row():
    """RED: the own older row and a house row of the pair that carries the import's
    rung (as a walker row does): the house row stands, so the record is
    pair_stands."""
    t = NOW
    s0 = t - DAY
    staging = {PAIR: [_staged("f", t - DAY, ("o-0",), s0)]}
    rows = {PAIR: [_offer("o-0", s0), _offer("h-1", t - 2 * DAY)]}
    got = _outcomes([_rec(1, "a", t)], rows=rows, staging=staging)
    assert got == {_sha("a"): "pair_stands"}, "a row no staging row names stands"


def test_import1_plan_p11_own_id_and_stamp_with_another_rung_stands():
    """RED: a row with the own id and the equal stamp but another rung (the
    operator's re-entry) is not own: pair_stands."""
    t = NOW
    s0 = t - DAY
    staging = {PAIR: [_staged("f", t - DAY, ("o-0",), s0)]}
    rows = {PAIR: [_offer("o-0", s0, rung="operator")]}
    got = _outcomes([_rec(1, "a", t)], rows=rows, staging=staging)
    assert got == {_sha("a"): "pair_stands"}, "the rung is part of own"


def test_import1_plan_p12_own_row_of_a_taken_down_staging_row_is_left_out():
    """RED: an own row whose staging row is already withdrawn or replaced (its offer
    still stands; the plan takes the later write to remove it first) is left out of
    the pair read: offer. A staging row with no offer written, or one in another
    state, names no own row: pair_stands."""
    t = NOW
    s0 = t - DAY
    rows = {PAIR: [_offer("o-0", s0)]}
    record = _rec(1, "a", t)
    for state in ("withdrawn", "replaced"):
        staging = {PAIR: [_staged("f", t - DAY, ("o-0",), s0, state=state)]}
        got = _outcomes([record], rows=rows, staging=staging)
        assert got == {_sha("a"): "offer"}, "a %s staging row's own row" % state
    zero = _staged("f", t - DAY, ("o-0",), s0)
    zero["offers_written"] = 0
    got = _outcomes([record], rows=rows, staging={PAIR: [zero]})
    assert got == {_sha("a"): "pair_stands"}, "no offer written, no own row"
    held = _staged("f", t - DAY, ("o-0",), s0, state="held")
    got = _outcomes([record], rows=rows, staging={PAIR: [held]})
    assert got == {_sha("a"): "pair_stands"}, "a held staging row names no own row"


def test_import1_plan_p13_older_record_of_a_pair_in_the_same_file():
    """RED: two records of one pair in one file: the newer gets the offer, the older
    is pair_newer, in either line order."""
    t = NOW
    older, newer = _rec(1, "b", t - HOUR), _rec(2, "c", t)
    want = {_sha("b"): "pair_newer", _sha("c"): "offer"}
    for i, records in enumerate(([older, newer], [newer, older])):
        assert _outcomes(records) == want, "line order %d" % i


# ---------------------------------------------------------------------------------
# p14, p15: the counts of the outcomes and the ticket
# ---------------------------------------------------------------------------------


def test_import1_plan_p14_outcome_counts():
    """RED: the four outcome counts, zeros included; a file sent twice counts only
    d4_known."""
    counts = _name("outcome_counts")
    outcomes = {
        _sha("a"): "known",
        _sha("b"): "known",
        _sha("c"): "pair_stands",
        _sha("d"): "offer",
        _sha("e"): "outside_walk",
        _sha("f"): "pair_newer",
    }
    want = dict(d4_known=2, d4_pair_newer=1, d4_pair_stands=1, d4_outside_walk=1)
    assert dict(counts(outcomes)) == want, "the outcome counts"
    assert dict(counts({})) == dict.fromkeys(COUNT_KEYS, 0), "every key, zero"
    t = NOW
    records = [_rec(1, "a", t), _rec(2, "b", t - HOUR, variant="v2")]
    again = _outcomes(records, known=[_sha("a"), _sha("b")])
    want = dict(dict.fromkeys(COUNT_KEYS, 0), d4_known=2)
    assert dict(counts(again)) == want, "a file sent twice"


def test_import1_plan_p15_dry_ticket():
    """RED: the ticket is int of the first 12 hex of sha256 over "d4", the file digest
    and one sorted line of the ticket's counts, joined by line breaks (a count outside
    the list is not read): equal counts give the same ticket; each count of the list
    and the file digest move it. Every count of the list is read: a missing one raises
    KeyError, one that is not a plain integer (a bool, a float, a text) raises
    ValueError naming its key."""
    ticket = _name("dry_ticket")
    assert set(_name("TICKET_KEYS")) == set(TICKET_KEYS), "the counts the ticket reads"
    counts = {key: 3 for key in TICKET_KEYS}
    sha = _sha("9")
    first = ticket(sha, dict(counts))
    assert first == _ticket_model(sha, counts), "the ticket's form"
    assert ticket(sha, dict(counts)) == first, "the same counts, the same ticket"
    still = [k for k in TICKET_KEYS if ticket(sha, dict(counts, **{k: 4})) == first]
    assert not still, "counts that do not move the ticket: %s" % ", ".join(still)
    assert ticket(sha, dict(counts, builder_refused=0)) != first, "builder_refused"
    assert ticket(_sha("8"), dict(counts)) != first, "the file digest"
    assert ticket(sha, dict(counts, lines=7)) == first, "a count outside the list"
    short = dict(counts)
    del short["record_known"]
    err = _raised(ticket, sha, short)
    assert isinstance(err, KeyError), "a missing count raises KeyError"
    for value in (True, 2.0, "3"):
        err = _raised(ticket, sha, dict(counts, pair_newer=value))
        kind = type(value).__name__
        assert isinstance(err, ValueError), "a %s count raises ValueError" % kind
        assert "pair_newer" in str(err), "the ValueError names the key"


# ---------------------------------------------------------------------------------
# p16: no numeric literal of the readers' constants in the plan module
# ---------------------------------------------------------------------------------


def test_import1_plan_p16_no_reader_constant_as_a_literal():
    """RED: the plan module holds no numeric literal (nor a product or sum of
    literals) equal to a constant of the stored-price step it models; it reads them
    from that module."""
    _plan()
    spf = _spf()
    values = {name: getattr(spf, name) for name in SV0_USED}
    found = []
    for node in ast.walk(_tree(PLAN_REL)):
        value = _number(node)
        if value is None:
            continue
        for name, constant in values.items():
            if value == constant:
                found.append("%s at line %d" % (name, node.lineno))
    assert not found, "literals of the readers' constants: %s" % ", ".join(found)


# ---------------------------------------------------------------------------------
# CONTROL rows
# ---------------------------------------------------------------------------------


def test_import1_plan_q01_no_store_call_in_the_changed_scripts():
    """CONTROL: the judge, the categories module and the linear match module import
    no network or process module and name no store call (table, rpc, storage, from_,
    execute)."""
    for rel in CHECKED_REL:
        tree = _tree(rel)
        mods = sorted({m for m in _imported(tree) if m.split(".")[0] in NETWORK_ROOTS})
        assert not mods, "%s imports %s" % (rel, ", ".join(mods))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute):
                where = "%s names a store call at line %d" % (rel, node.lineno)
                assert node.attr not in STORE_ATTRS, where


def test_import1_plan_q02_reader_constants_stand():
    """CONTROL: the constants the plan reads stand in the stored-price module as
    positive numbers, the walk window is six hours, and that module imports no house
    module at its top."""
    spf = _spf()
    for name in SV0_USED:
        value = getattr(spf, name, None)
        number = type(value) in (int, float) and value > 0
        assert number, "%s is no positive number" % name
    assert spf.SV0_WALK_WINDOW_SECONDS == 6 * 3600, "the walk window is six hours"
    top = []
    for node in _tree(SPF_REL).body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            top.extend(_imported(node))
    house = sorted(m for m in top if m.split(".")[0] in ("app", "scripts"))
    assert not house, "house modules at the top: %s" % ", ".join(house)


def test_import1_plan_q03_shared_rules_loop_gains_no_import_or_read():
    """CONTROL: the shared rules loop's file imports the modules it imports at base,
    names the environment as often as at base and names no store call (table, rpc,
    storage, from_, execute)."""
    tree = _tree(JW_REL)
    mods = sorted(set(_imported(tree)))
    assert mods == sorted(JW_IMPORTS), "its imports: %s" % ", ".join(mods)
    env = sum(1 for node in ast.walk(tree) if _word(node) in ENV_NAMES)
    assert env == JW_ENV_NAMES, "it names the environment %d times" % env
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            where = "it names a store call at line %d" % node.lineno
            assert node.attr not in STORE_ATTRS, where


# ---------------------------------------------------------------------------------
# The worlds of the model's rows
# ---------------------------------------------------------------------------------

# The model's rows run after the stored-price step's strict start, so its own per-row
# test passes their rows.
D4_NOW = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
CARD_FRESH = timedelta(days=7)
CARD_SKEW = timedelta(seconds=300)
SHOP_FACTS = {
    "country": "BH",
    "currency_hint": "BHD",
    "status": "live",
    "deny": False,
    "tos": {"verdict": "allowed"},
}
# The stored-price step's per-row test answers this word for a row that passed every
# test before the candidate lookup (q04 holds it at base).
NO_CANDIDATE = "no_candidate"
DH = "app.services.deny_hosts"
PDS = "app.services.product_data_service"
SERVE = "app.services.kb_serve"
CARD_KEYS = ("variant_id", "merchant_id", "market", "observed_currency")


class _HostRules:
    """Stands in for the reader's host helper in the pure rows: a host is read in
    lower case, no host is denied, every address is allowed."""

    @staticmethod
    def normalize_host(value):
        return value.strip().lower() if isinstance(value, str) else ""

    @staticmethod
    def is_denied_host(host):
        return False

    @staticmethod
    def kb_source_allowed(value):
        return True


def _raised(func, *args, **kwargs):
    """The exception a call raises, or None."""
    try:
        func(*args, **kwargs)
    except Exception as exc:  # noqa: BLE001 - the row reads the exception's type
        return exc
    return None


def _shop(n):
    return "shop-%d.example.test" % n


def _row(oid, vid, host, seen, **extra):
    """A kb_offers row as the snapshot reads it back (its times with an offset)."""
    row = {
        "id": oid,
        "variant_id": vid,
        "merchant_id": host,
        "market": "BH",
        "amount": 10.0,
        "observed_currency": "BHD",
        "evidence_rung": "platform_api",
        "list_vs_sale": "unknown",
        "in_stock": True,
        "last_seen": _text(seen),
        "captured_at": _text(seen),
        "canonical_url": "https://%s/p/%s" % (host, vid),
    }
    row.update(extra)
    return row


def _own(oid, vid, host, seen, **extra):
    """An import row: the import's rung, at its shop's stamp."""
    return _row(oid, vid, host, seen, evidence_rung=RUNG, **extra)


def _seen(row):
    return datetime.fromisoformat(row["last_seen"])


def _shop_newest(rows):
    """Each shop's newest last_seen of any age and size (the reader's own read)."""
    out = {}
    for row in rows:
        host, seen = row["merchant_id"], _seen(row)
        if host not in out or seen > out[host]:
            out[host] = seen
    return out


def _allowed(url):
    """The source test the card count is given in the pure rows."""
    return isinstance(url, str) and url.startswith("https://")


def _d4(before, after, products=None, own=(), **given):
    """The model's six counts over BEFORE and AFTER (the planned rows are AFTER's new
    ids); each shop's newest before is read from BEFORE as the reader reads it, and
    every shop has the facts of a live shop of the served market, unless the row
    gives its own."""
    model = _name("d4_model_counts")
    newest = given.pop("shop_newest", None)
    if newest is None:
        newest = _shop_newest(before)
    planned = {r["id"] for r in after} - {r["id"] for r in before}
    hosts = {r["merchant_id"] for r in list(before) + list(after)}
    args = {
        "now": D4_NOW,
        "shop_newest": newest,
        "planned": frozenset(planned),
        "own": frozenset(own),
        "products": dict(products or {}),
        "shops": {host: dict(SHOP_FACTS) for host in hosts},
        "dh": _HostRules(),
        "card_fresh": CARD_FRESH,
        "card_skew": CARD_SKEW,
        "source_allowed": _allowed,
    }
    args.update(given)
    got = dict(model(list(before), list(after), **args))
    assert set(got) == set(D4_KEYS), "the model's counts are not the six"
    return got


def _only(key):
    return dict(dict.fromkeys(D4_KEYS, 0), **{key: 1})


def _none():
    return dict.fromkeys(D4_KEYS, 0)


# ---------------------------------------------------------------------------------
# p17 to p22: the model of what the app's two readers would lose, one count a row
# ---------------------------------------------------------------------------------


def test_import1_plan_p17_d4_sizes_shop_bound():
    """RED: a size with five shops in the last 30 days gains a sixth by the import:
    the shop bound refuses it after and not before."""
    t = D4_NOW
    before = [_row("h-%d" % i, "v1", _shop(i), t - HOUR) for i in range(1, 6)]
    after = before + [_own("o-1", "v1", _shop(6), t - 2 * HOUR)]
    got = _d4(before, after, {"p1": ("v1",)})
    assert got == _only("d4_sizes_shop_bound"), "one size crosses the shop bound"


def test_import1_plan_p18_d4_sizes_row_bound():
    """RED: a size with one row short of the row bound in the last 30 days (and one
    older row) gains one row by the import: the row bound refuses it after."""
    t = D4_NOW
    before = [_row("h-%d" % i, "v1", SHOP_A, t - (i + 1) * MINUTE) for i in range(500)]
    before.append(_row("h-old", "v1", SHOP_A, t - 31 * DAY))
    after = before + [_own("o-1", "v1", SHOP_B, t - 2 * HOUR)]
    got = _d4(before, after, {"p1": ("v1",)})
    assert got == _only("d4_sizes_row_bound"), "one size crosses the row bound"


def test_import1_plan_p19_d4_sizes_left_feed():
    """RED: a shop's house row of one size is its newest; the import's row of another
    size at that shop's stamp, seven hours later, leaves the house row's size behind
    the shop's walk."""
    t = D4_NOW
    before = [
        _row("h-1", "v1", SHOP_A, t - 8 * HOUR),
        _row("h-2", "v2", SHOP_C, t - 30 * MINUTE),
    ]
    after = before + [_own("o-1", "v2", SHOP_A, t - HOUR)]
    got = _d4(before, after, {"p1": ("v1",), "p2": ("v2",)})
    assert got == _only("d4_sizes_left_feed"), "one size and shop left behind"


def test_import1_plan_p20_d4_prices_far():
    """RED: one house shop's price stands alone before; the import's price of the same
    size more than the far ratio above it makes the house price far after."""
    t = D4_NOW
    before = [_row("h-1", "v1", SHOP_A, t - HOUR)]
    after = before + [_own("o-1", "v1", SHOP_B, t - 2 * HOUR, amount=16.0)]
    got = _d4(before, after, {"p1": ("v1",)})
    assert got == _only("d4_prices_far"), "one house price turns far"


def test_import1_plan_p21_d4_sizes_collide():
    """RED: the import's two rows of one size at one shop, a list price below the sale
    price, collide in that shop's walk after; nothing collided before."""
    t = D4_NOW
    before = [_row("h-1", "v1", SHOP_C, t - HOUR)]
    after = before + [
        _own("o-1", "v1", SHOP_A, t - 2 * HOUR, list_vs_sale="list"),
        _own("o-2", "v1", SHOP_A, t - 2 * HOUR, amount=12.0, list_vs_sale="sale"),
    ]
    got = _d4(before, after, {"p1": ("v1",)})
    assert got == _only("d4_sizes_collide"), "one size collides"


def test_import1_plan_p22_d4_card_prices_moved():
    """RED: the import's row is the newest fresh row of the product: the card's price
    comes from it after and from a house row before."""
    t = D4_NOW
    before = [_row("h-1", "v1", SHOP_B, t - 3 * HOUR)]
    after = before + [_own("o-1", "v1", SHOP_A, t - HOUR)]
    got = _d4(before, after, {"p1": ("v1",)})
    assert got == _only("d4_card_prices_moved"), "one card price moves"


def _collide_pair(host, when):
    """The import's two rows of one size at one shop that collide: a list price below
    the sale price, at one stamp."""
    return [
        _own("o-1", "v1", host, when, list_vs_sale="list"),
        _own("o-2", "v1", host, when, amount=12.0, list_vs_sale="sale"),
    ]


def test_import1_plan_p41_a_bound_comes_before_the_shop_states():
    """RED: the stored-price step tests its row bound, then its shop bound, and judges
    a size's shops only when both pass. A size it refuses before counts nowhere; a
    size it refuses after counts once, under the bound that refuses it."""
    t = D4_NOW
    products = {"p1": ("v1",), "p2": ("v2",)}
    # refused by the row bound before and after: its shop left behind counts nothing
    before = [
        _row("h-%d" % i, "v1", SHOP_A, t - 8 * HOUR - i * MINUTE) for i in range(501)
    ]
    before.append(_row("h-x", "v2", SHOP_C, t - 30 * MINUTE))
    after = before + [_own("o-1", "v2", SHOP_A, t - HOUR)]
    got = _d4(before, after, products)
    assert got == _none(), "refused before and after: nothing moves"
    # refused by the row bound before: a sixth shop after counts nothing
    before = [
        _row("h-%d" % i, "v1", _shop(1 + i % 5), t - (i + 1) * MINUTE)
        for i in range(501)
    ]
    after = before + [_own("o-1", "v1", _shop(6), t - 2 * HOUR)]
    got = _d4(before, after, products)
    assert got == _none(), "refused before: no shop bound"
    # the row bound refuses after: the colliding rows it holds count nothing more
    before = [_row("h-%d" % i, "v1", SHOP_C, t - (i + 1) * MINUTE) for i in range(499)]
    after = before + _collide_pair(SHOP_A, t - 2 * HOUR)
    got = _d4(before, after, products)
    assert got == _only("d4_sizes_row_bound"), "the row bound only"
    # the shop bound refuses after: the same
    before = [_row("h-%d" % i, "v1", _shop(i), t - HOUR) for i in range(1, 6)]
    after = before + _collide_pair(_shop(6), t - 2 * HOUR)
    got = _d4(before, after, products)
    assert got == _only("d4_sizes_shop_bound"), "the shop bound only"


def test_import1_plan_p42_an_id_named_by_two_staging_rows():
    """RED: two staging rows of the pair name one offer id with two stamps (one row
    replaced, one written): the offer row at either stamp is the import's own, in
    either order of the staging rows; the pair read and own_row_ids agree."""
    t = NOW
    s1, s2 = t - 2 * DAY, t - DAY
    first = _staged("e", t - 2 * DAY, ("o-0",), s1, state="replaced")
    second = _staged("f", t - DAY, ("o-0",), s2)
    row = _offer("o-0", s2)
    own_row_ids = _name("own_row_ids")
    for staged in ([first, second], [second, first]):
        got = _outcomes([_rec(1, "a", t)], rows={PAIR: [row]}, staging={PAIR: staged})
        assert got == {_sha("a"): "offer"}, "the own row stands in one order"
        assert list(own_row_ids([row], staged)) == ["o-0"], "own_row_ids differs"


def test_import1_plan_p43_inputs_given_as_one_shot_iterables():
    """RED: the rows and the staging rows of a pair may be given as iterables that can
    be read once: the plan reads each pair's inputs once, so two records of one pair
    both see them (the older one is pair_newer, the newer one meets the house row)."""
    t = NOW
    older, newer = _rec(1, "a", t - HOUR), _rec(2, "b", t)
    house = _offer("h-1", t - DAY, rung="platform_api")
    rows = {PAIR: (row for row in [house])}
    staging = {PAIR: (row for row in [])}
    got = _outcomes([older, newer], rows=rows, staging=staging)
    want = {_sha("a"): "pair_newer", _sha("b"): "pair_stands"}
    assert got == want, "a pair's rows read once were gone for its second record"


def test_import1_plan_p44_after_refuses_a_broken_plan():
    """RED: AFTER is not built from a broken plan: a planned row that is not a mapping,
    and an offer record that has no planned rows, each raise ValueError."""
    _after("offer")
    err = _raised(_after, "offer", new={_sha("a"): ["not a row"]})
    assert isinstance(err, ValueError), "a planned row that is no mapping"
    err = _raised(_after, "offer", new={_sha("b"): []})
    assert isinstance(err, ValueError), "an offer record without planned rows"


def test_import1_plan_p45_times_as_the_store_and_the_reader_write_them():
    """RED: a time is read as the store reads it back and as the stored-price step
    reads it: with a Z, with an offset, and a text without a zone as UTC; a text that
    is no time, or no text, reads as None."""
    parse_time = _name("parse_time")
    assert parse_time("2026-12-01T12:00:00Z") == NOW, "a Z"
    assert parse_time("2026-12-01T15:00:00+03:00") == NOW, "an offset"
    assert parse_time("2026-12-01T12:00:00") == NOW, "no zone reads as UTC"
    assert parse_time("not a time") is None, "no time"
    assert parse_time(None) is None, "no text"


# ---------------------------------------------------------------------------------
# p23 to p28: each model equals the readers' own code
# ---------------------------------------------------------------------------------

# The stored-price step's harness, copied from tests/test_sv0_offer.py (tests do not
# import each other): its switch and the names it clears, its clock, its invented
# product, its in-memory store behind a fake client and its run; the module's seams
# are replaced by monkeypatch inside the row only.
SV0_SWITCH = "ENABLE_SV0_STORED_PRICE"
SV0_CLEARED_ENV = (
    "ENABLE_SV0_STORED_PRICE",
    "ENABLE_KB_FIRST_SERVE",
    "ENABLE_EXACT_PRICE_GATE",
    "ENABLE_NORMALIZE_WORDS_EMPTY_FIX",
    "ENABLE_DATA_GUARDS_V2",
    "ENABLE_REGION_CURRENCY_GUARD",
    "ENABLE_PRESCORING_SHOWABLE_GUARD",
    "ENABLE_SHOWABLE_NAME_IDENTITY",
    "ENABLE_VARIANT_DESCRIPTOR_AXES",
    "ENABLE_LISTING_MATCH_GUARD",
    "ENABLE_LISTING_MATCH_PLAIN_LINES",
    "ENABLE_MATCH_FOLD",
    "ENABLE_MATCH_BASE_GUARDS",
    "ENABLE_MATCH_TWIN_GUARDS",
    "ENABLE_FRAGRANCE_GLASS_EXEMPTION",
    "ENABLE_BUDGET_FRAGRANCE_FLOOR",
    "ENABLE_SYNC_DB_OFFLOAD",
)
SV0_NOW = datetime(2026, 12, 12, 6, 0, 0, tzinfo=timezone.utc)
SV0_MONO = 1000.0
SV0_LINE = re.compile(r"^\[SV0\] slots=(\d+) served=(\d+) r0=(\S+) r1=(\S+) ms=(\d+)$")
SV0_TABLES = {
    "kb_products": "products",
    "kb_variants": "variants",
    "kb_offers": "offers",
    "kb_merchants": "merchants",
}
SV0_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
F_ID = "fragrances|alpha+testhouse|ember-nine|EDP"
F_NAME = "Testhouse Alpha Ember Nine Eau de Parfum 100ml"
BRAND_A = "Testhouse Alpha"
ASK_A = "Testhouse Alpha Ember Nine EDP 100ml"
OTHER = "Testhouse Beta Quiet Harbour EDP 100ml"
F_SLUG = "testhouse-alpha-ember-nine-edp-100ml"
# The product card's harness, copied from tests/test_s81_s18_kb_first_serve.py: the
# names it clears before classify runs.
S18_CLEARED_ENV = (
    "ENABLE_KB_FIRST_SERVE",
    "ENABLE_VERDICT_CACHE_LOG",
    "KB_FIRST_SERVE_TIMEOUT_SECONDS",
    "KB_FIRST_SERVE_MAX_ASOF_DAYS",
    "VERDICT_CACHE_LOG_MAX_KEYS",
    "ENABLE_SYNC_DB_OFFLOAD",
    "OPENAI_MODEL_VERDICT",
    "ENABLE_KB_INGEST",
    "ENABLE_FIELD_STATUS_METADATA",
    "KB_INGEST_GAP_MAX",
    "ENABLE_LIVE_ROBOTS_REGISTRY",
    "ENABLE_LIVE_ROBOTS_HEALTH_FLUSH",
    "ENABLE_PARSE_PRESPLIT",
    "ENABLE_PARSE_BUDGET",
    "PARSE_TIMEOUT_SECONDS",
    "ENABLE_UNIFIED_SEARCH_BOUND",
    "UNIFIED_SEARCH_TIMEOUT_SECONDS",
    "ENABLE_PHASE2_RESIDUAL_GUARD",
    "PHASE2_MIN_RESIDUAL_SECONDS",
    "DEBUG_STAGE_TIMINGS",
    "ENABLE_FULL_STREAM_DEADLINE",
    "ENABLE_RESULT_STATUS_METADATA",
    "ENABLE_LLM_LEDGER_V2",
    "ENABLE_LLM_SPEND_BREAKER",
    "ENABLE_ANTHROPIC_TEXT",
    "ENABLE_ANTHROPIC_VISION",
    "ENABLE_ANTHROPIC_VERDICT",
    "ENABLE_ANTHROPIC_CRITIC",
    "ENABLE_ANTHROPIC_MODERATION",
    "ENABLE_SONNET_ESCALATION",
    "ENABLE_OPENAI_PRE_V3",
    "ENABLE_FRAGRANCE_ONLY_GATE",
    "ENABLE_JSONLD_RATING",
    "ENABLE_IMAGE_PIPELINE_V2",
    "ENABLE_DATA_GUARDS_V2",
    "ENABLE_PREVERDICT_DISCONNECT_ABORT",
    "ENABLE_TIER_FILL_RESIDUAL_GUARD",
    "ENABLE_ALL_TIMEOUT_CAP_AS_TIMEOUT",
    "ENABLE_REQUEST_CONTEXT_HEADERS",
    "ENABLE_PAID_ROUTE_METERING",
    "ENABLE_COMPARE_AUTH_REQUIRED",
    "ENABLE_SEARCH_LOG_TRUTH",
    "ENABLE_COMPARISON_ID_ECHO",
    "ENABLE_ANON_USAGE_GATE",
    "ENABLE_CAMERA_FAILURE_ENVELOPE",
    "ENABLE_VISION_IDENTITY_V2",
    "ENABLE_DEVICE_DAILY_QUOTA",
    "ENABLE_RIYADH_RESET",
    "ENABLE_ARABIC_VERDICT_OUTPUT",
    "ENABLE_RESULT_GATE",
)


def _sv0_env(monkeypatch):
    """The offer test's own set-up, run inside the row: the app first, then the
    names it clears."""
    import app.main  # noqa: F401

    for name in SV0_CLEARED_ENV:
        monkeypatch.delenv(name, raising=False)
    spf = _spf()
    for name in (spf.SV0_SIZE_PEND_SWITCH, spf.SV0_MARKET_BOUND_SWITCH):
        monkeypatch.delenv(name, raising=False)


def _s18_env(monkeypatch):
    """The first-serve test's own set-up, run inside the row: the app first, then the
    names it clears."""
    import app.main  # noqa: F401

    for name in S18_CLEARED_ENV:
        monkeypatch.delenv(name, raising=False)


def _sv0_iso(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%S+00:00")


def _sv0_parse(value):
    try:
        out = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return out if out.tzinfo else out.replace(tzinfo=timezone.utc)


def _sv0_after(value, floor):
    seen = _sv0_parse(value)
    return seen is not None and seen >= floor


def _sv0_when(row, column):
    return _sv0_parse(row.get(column)) or SV0_EPOCH


def _sv0_url(host, slug=None):
    return "https://" + host + "/products/" + (slug or F_SLUG)


class _Sv0Store:
    """The offer test's in-memory store: four tables, rows as the client returns
    them."""

    def __init__(self):
        self.products, self.variants, self.offers, self.merchants = [], [], [], []

    def product(self, pid, brand, name):
        row = {"id": pid, "brand": brand, "name": name, "concentration": "EDP"}
        self.products.append(dict(row, audience=None))
        return pid

    def variant(self, pid, size=100):
        vid = "%s|%s" % (pid, size)
        row = {"id": vid, "product_id": pid, "concentration": "EDP", "size_ml": size}
        self.variants.append(row)
        return vid

    def shop(self, host, **facts):
        self.merchants = [m for m in self.merchants if m["host"] != host]
        self.merchants.append(dict(SHOP_FACTS, host=host, **facts))

    def offer(self, oid, vid, host, seen, **kw):
        stamp = _sv0_iso(seen)
        row = {
            "id": oid,
            "variant_id": vid,
            "merchant_id": host,
            "market": kw.pop("market", "BH"),
            "amount": kw.pop("amount", 25.0),
            "observed_currency": kw.pop("currency", "BHD"),
            "evidence_rung": kw.pop("rung", "platform_api"),
            "size_ml": None,
            "list_vs_sale": kw.pop("lvs", "unknown"),
            "in_stock": kw.pop("in_stock", True),
            "first_seen": stamp,
            "last_seen": stamp,
            "captured_at": stamp,
            "canonical_url": kw.pop("url", _sv0_url(host)),
        }
        assert not kw, "an offer field the store does not know"
        self.offers.append(row)
        if not any(m["host"] == host for m in self.merchants):
            self.shop(host)


class _Sv0Query:
    """The offer test's fake query: the filters, the order and the limit it reads."""

    def __init__(self, client, table):
        self.client, self.table = client, table
        self.rec = {
            "table": table,
            "select": None,
            "filters": [],
            "order": None,
            "limit": None,
        }

    def _f(self, *item):
        self.rec["filters"].append(list(item))
        return self

    def select(self, columns, *args, **kwargs):
        self.rec["select"] = columns
        return self

    def ilike(self, column, pattern):
        return self._f("ilike", column, pattern)

    def in_(self, column, values):
        return self._f("in_", column, list(values))

    def gte(self, column, value):
        return self._f("gte", column, value)

    def eq(self, column, value):
        return self._f("eq", column, value)

    def order(self, column, desc=False, **kwargs):
        self.rec["order"] = [column, bool(desc)]
        return self

    def limit(self, n):
        self.rec["limit"] = n
        return self

    def execute(self):
        self.client.queries.append(copy.deepcopy(self.rec))
        rows = getattr(self.client.store, SV0_TABLES[self.table])
        out = [dict(r) for r in rows]
        for op, column, value in self.rec["filters"]:
            if op == "ilike":
                needle = value.strip("%").lower()
                out = [r for r in out if needle in str(r.get(column) or "").lower()]
            elif op == "in_":
                out = [r for r in out if r.get(column) in value]
            elif op == "eq":
                out = [r for r in out if r.get(column) == value]
            elif op == "gte":
                floor = _sv0_parse(value)
                out = [r for r in out if _sv0_after(r.get(column), floor)]
        if self.rec["order"]:
            column, desc = self.rec["order"]
            out.sort(key=lambda r: _sv0_when(r, column), reverse=desc)
        limit = self.rec["limit"]
        if limit is not None:
            out = out[:limit]
        if self.table == "kb_offers" and self.rec["select"] == "last_seen":
            out = [{"last_seen": r["last_seen"]} for r in out]
        return types.SimpleNamespace(data=out)


class _Sv0Client:
    """The offer test's fake service-role client over the in-memory store."""

    def __init__(self, store):
        self.store = store
        self.queries = []

    def table(self, name):
        return _Sv0Query(self, name)

    def rpc(self, *args, **kwargs):
        raise AssertionError("the stored-price step calls no rpc")


def _sv0_pd(full_name):
    return {
        "brand": "",
        "name": full_name,
        "full_name": full_name,
        "variant": None,
        "category": "fragrances",
        "price": None,
        "best_price": None,
        "currency": "BHD",
        "retailer": None,
    }


def _sv0_prod(name, kind):
    return {
        "brand": "",
        "name": name,
        "variant": None,
        "category": "fragrances",
        "search_query": name,
        kind: True,
    }


def _sv0_run(mp, caplog, spf, store):
    """Drives the stored-price step once as the offer test does (slot 0 asks ASK_A as
    an explicit pair half, slot 1 is a camera product): (slot 0's reason, the amount
    and shop of the price it filled, or None)."""
    mp.setenv(SV0_SWITCH, "true")
    mp.setattr(spf, "SV0_EXTRA_HOUSES", ())
    mp.setattr(spf, "SV0_PLACE_WORDS", frozenset(spf.SV0_PLACE_WORDS))
    client = _Sv0Client(store)
    mp.setattr(spf, "_admin_client", lambda: client)
    mp.setattr(spf, "_now", lambda: SV0_NOW)
    mp.setattr(spf, "_monotonic", lambda: SV0_MONO)
    pd = [_sv0_pd(ASK_A), _sv0_pd(OTHER)]
    products = [_sv0_prod(ASK_A, "_explicit"), _sv0_prod(OTHER, "_vision")]
    caplog.set_level(logging.INFO)
    root = logging.getLogger()
    if caplog.handler not in root.handlers:
        # the app's first import in a session sets logging up anew and drops the
        # capture's handler: a row must not depend on what loaded the app before it
        root.addHandler(caplog.handler)
    caplog.clear()
    fill = spf.fill_missing_prices(
        pd,
        products,
        query="%s vs %s" % (ASK_A, OTHER),
        explicit_pair=(ASK_A, OTHER),
        region="bahrain",
        category="fragrances",
        deadline=None,
    )
    asyncio.run(fill)
    lines = []
    for record in caplog.records:
        text = record.getMessage()
        if record.levelno == logging.INFO and text.startswith("[SV0]"):
            lines.append(text)
    assert len(lines) == 1, "the stored-price step logged %d lines" % len(lines)
    match = SV0_LINE.match(lines[0])
    assert match, "the stored-price step's line has another form"
    price = pd[0]["price"]
    if not isinstance(price, dict):
        return match.group(3), None
    return match.group(3), (price.get("amount"), price.get("retailer"))


def _spec(oid, host, ago, **kw):
    """One invented offer row of a world: its id, shop, age and fields."""
    return oid, host, ago, kw


def _sv0_store(specs, shops):
    store = _Sv0Store()
    store.product(F_ID, BRAND_A, F_NAME)
    vid = store.variant(F_ID)
    for host, facts in shops.items():
        store.shop(host, **facts)
    for oid, host, ago, kw in specs:
        kw = dict(kw)
        size = kw.pop("size", vid)
        store.offer(oid, size, host, SV0_NOW - ago, **kw)
    return store


def _sv0_worlds(mp, caplog, worlds, key, word):
    """Each world (house rows, planned rows, shop facts) run through the stored-price
    step's whole lookup before and after its planned rows, and through the model:
    (per world: whether its slot's answer moved to the word, and the model's count
    of the key)."""
    spf = importlib.import_module(SPF)
    dh = importlib.import_module(DH)
    moved, model = [], []
    for house, planned, shops in worlds:
        before = _sv0_store(house, shops)
        after = _sv0_store(list(house) + list(planned), shops)
        old = _sv0_run(mp, caplog, spf, before)
        new = _sv0_run(mp, caplog, spf, after)
        moved.append(int(old != new and new[0] == word))
        got = _d4(
            before.offers,
            after.offers,
            now=SV0_NOW,
            shops={m["host"]: m for m in after.merchants},
            dh=dh,
            source_allowed=dh.kb_source_allowed,
        )
        model.append(got[key])
    return moved, model


def test_import1_plan_p23_left_feed_equals_the_reader(monkeypatch, caplog):
    """RED: a shop gains an import row of another size six hours and a second after
    its house row (left behind), another exactly six hours after (inside), and a
    third, whose house row is older than the age limit (the reader filters it),
    gains one too (left behind). The model's left-feed count equals the slots whose
    answer moved to left_feed."""
    _name("d4_model_counts")
    _sv0_env(monkeypatch)
    a = _shop(1)
    other = {"size": "other|50", "url": _sv0_url(a, "other-50ml")}
    late = [_spec("o-1", a, 2 * HOUR, **other)]
    worlds = (
        ([_spec("h-1", a, 8 * HOUR + SECOND)], late, {}),
        ([_spec("h-1", a, 8 * HOUR)], late, {}),
        ([_spec("h-1", a, 8 * DAY)], late, {}),
    )
    key, word = "d4_sizes_left_feed", "left_feed"
    moved, model = _sv0_worlds(monkeypatch, caplog, worlds, key, word)
    assert sum(moved) == 2, "the invented worlds move two slots"
    assert model == moved, "the model counts %s, the reader moved %s" % (model, moved)


def test_import1_plan_p24_shop_bound_equals_the_reader(monkeypatch, caplog):
    """RED: a size with five shops, one of them outside the served market (the reader
    filters its row, but counts its shop), gains a sixth; a size with three gains a
    fourth. The model's shop-bound count equals the slots whose answer moved to
    too_many."""
    _name("d4_model_counts")
    _sv0_env(monkeypatch)
    five = [_spec("h-%d" % i, _shop(i), HOUR) for i in range(1, 6)]
    three = [_spec("h-%d" % i, _shop(i), HOUR) for i in range(1, 4)]
    planned = [_spec("o-1", _shop(6), 2 * HOUR, rung=RUNG)]
    outside = {_shop(5): {"country": "QA"}}
    worlds = ((five, planned, outside), (three, planned, {}))
    key, word = "d4_sizes_shop_bound", "too_many"
    moved, model = _sv0_worlds(monkeypatch, caplog, worlds, key, word)
    assert sum(moved) == 1, "the invented worlds move one slot"
    assert model == moved, "the model counts %s, the reader moved %s" % (model, moved)


def test_import1_plan_p25_row_bound_equals_the_reader(monkeypatch, caplog):
    """RED: a size one row short of the row bound in the last 30 days (one of its rows
    without an amount, which the reader filters but counts, and one row older than
    30 days) gains one row; a size of ten rows gains one. The model's row-bound count
    equals the slots whose answer moved to too_many."""
    _name("d4_model_counts")
    _sv0_env(monkeypatch)
    a, b = _shop(1), _shop(2)
    limit = importlib.import_module(SPF).SV0_OFFER_ROWS_LIMIT
    full = [_spec("h-%d" % i, a, (i + 2) * MINUTE) for i in range(limit - 2)]
    full.append(_spec("h-none", a, MINUTE, amount=None))
    full.append(_spec("h-old", a, 31 * DAY))
    ten = [_spec("h-%d" % i, a, (i + 2) * MINUTE) for i in range(10)]
    planned = [_spec("o-1", b, 2 * HOUR, rung=RUNG)]
    worlds = ((full, planned, {}), (ten, planned, {}))
    key, word = "d4_sizes_row_bound", "too_many"
    moved, model = _sv0_worlds(monkeypatch, caplog, worlds, key, word)
    assert sum(moved) == 1, "the invented worlds move one slot"
    assert model == moved, "the model counts %s, the reader moved %s" % (model, moved)


def test_import1_plan_p26_far_equals_the_reader(monkeypatch, caplog):
    """RED: a house price of 10 gains an import price of 16 (far) or of 15 (exactly
    the ratio: not far); a house price of 10 beside a shop in the pool that serves
    nothing (its stock is out: the reader keeps it in the pool only) gains an import
    price of 16 (the median keeps the house price). The model's far count equals the
    slots whose answer moved to far_price."""
    _name("d4_model_counts")
    _sv0_env(monkeypatch)
    a, b, c = _shop(1), _shop(2), _shop(3)
    house = [_spec("h-1", a, HOUR, amount=10.0)]
    pooled = house + [_spec("h-2", c, HOUR, amount=10.0, in_stock=False)]
    worlds = (
        (house, [_spec("o-1", b, 2 * HOUR, amount=16.0, rung=RUNG)], {}),
        (house, [_spec("o-1", b, 2 * HOUR, amount=15.0, rung=RUNG)], {}),
        (pooled, [_spec("o-1", b, 2 * HOUR, amount=16.0, rung=RUNG)], {}),
    )
    key, word = "d4_prices_far", "far_price"
    moved, model = _sv0_worlds(monkeypatch, caplog, worlds, key, word)
    assert sum(moved) == 1, "the invented worlds move one slot"
    assert model == moved, "the model counts %s, the reader moved %s" % (model, moved)


def _list_and_sale(host, low, high, **kw):
    """The import's list and sale rows of one record at one shop."""
    return [
        _spec("o-1", host, 2 * HOUR, amount=low, lvs="list", rung=RUNG, **kw),
        _spec("o-2", host, 2 * HOUR, amount=high, lvs="sale", rung=RUNG, **kw),
    ]


def test_import1_plan_p27_collide_equals_the_reader(monkeypatch, caplog):
    """RED: a size without rows gains the import's list and sale rows at one shop: a
    list price below the sale price (collides), a list price above it (the sale price
    is kept), and the colliding pair with its stock not known (the reader's serve
    check filters both rows). The model's collision count equals the slots whose
    answer moved to collision."""
    _name("d4_model_counts")
    _sv0_env(monkeypatch)
    a = _shop(1)
    worlds = (
        ([], _list_and_sale(a, 10.0, 12.0), {}),
        ([], _list_and_sale(a, 12.0, 10.0), {}),
        ([], _list_and_sale(a, 10.0, 12.0, in_stock=None), {}),
    )
    key, word = "d4_sizes_collide", "collision"
    moved, model = _sv0_worlds(monkeypatch, caplog, worlds, key, word)
    assert sum(moved) == 1, "the invented worlds move one slot"
    assert model == moved, "the model counts %s, the reader moved %s" % (model, moved)


def _card_rank(row):
    """A row's place in the card's DISTINCT ON order (the largest is first)."""
    lvs = row["list_vs_sale"]
    sale = 2 if lvs is None else int(lvs == "sale")
    captured = datetime.fromisoformat(row["captured_at"])
    return _seen(row), sale, captured, row["id"]


def _card_offers(rows):
    """kb_product_card's offers, modelled in the row by its SQL: per (size, shop,
    market, currency) the first row by last_seen DESC, (list_vs_sale = 'sale') DESC
    (a NULL first), captured_at DESC, id DESC; then ordered by those four keys."""
    best = {}
    for row in rows:
        key = tuple(row[k] for k in CARD_KEYS)
        if key not in best or _card_rank(row) > _card_rank(best[key]):
            best[key] = row
    return [best[key] for key in sorted(best)]


def _card_price(serve, rows, vid):
    """The product card's own classify over the card of the rows: (amount, shop, as
    of) of the price it serves, or None."""
    card = {
        "product": {"id": "p-1", "brand": BRAND_A, "name": F_NAME},
        "variants": [{"id": vid, "size_ml": 100}],
        "offers": _card_offers(rows),
    }
    out = serve.classify(
        card,
        category="fragrances",
        region="bahrain",
        now=D4_NOW,
        accepts_asof=False,
    )
    price = out["price"]
    if not isinstance(price, dict):
        return None
    return price.get("amount"), price.get("retailer"), price.get("as_of")


def test_import1_plan_p28_card_equals_the_reader(monkeypatch):
    """RED: worlds of one product run through the card's row choice (its SQL order,
    modelled in the row) and the card's own classify before and after the planned
    rows: a list and a sale row of one record at one stamp (the sale row is the
    card's), two shops tied on time and amount (the first shop of the card's order
    keeps it), equal last_seen with another captured_at (the later capture is the
    card's), a row beyond the skew (not served), and with a fresh window of two days
    given to both, a planned row older than it (not served) and one inside it. The
    model's card count equals the products whose served price moved."""
    _name("d4_model_counts")
    _s18_env(monkeypatch)
    serve = importlib.import_module(SERVE)
    pds = importlib.import_module(PDS)
    t = D4_NOW
    a, b = _shop(1), _shop(2)
    v = "v-c1"
    old = {"captured_at": _text(t - 5 * HOUR), "amount": 12.0}
    worlds = (
        (
            [_row("h-1", v, b, t - HOUR, amount=11.0)],
            [
                _own("o-1", v, a, t - HOUR, list_vs_sale="sale"),
                _own("o-2", v, a, t - HOUR, amount=12.0, list_vs_sale="list"),
            ],
        ),
        ([_row("h-1", v, a, t - HOUR)], [_own("o-1", v, b, t - HOUR)]),
        ([_row("h-1", v, a, t - HOUR)], [_own("o-1", v, a, t - HOUR, **old)]),
        ([_row("h-1", v, b, t - HOUR)], [_own("o-1", v, a, t + CARD_SKEW + SECOND)]),
    )
    short = (
        ([_row("h-1", v, b, t - 3 * DAY)], [_own("o-1", v, a, t - 60 * HOUR)]),
        ([_row("h-1", v, b, t - 3 * DAY)], [_own("o-1", v, a, t - HOUR)]),
    )
    skew = timedelta(seconds=serve.FUTURE_SKEW_SECONDS)
    kb = serve.kb_leaf()
    moved, model = [], []
    for fresh, group in ((pds.GENUINE_PRICE_DB_TTL, worlds), (2 * DAY, short)):
        monkeypatch.setattr(pds, "GENUINE_PRICE_DB_TTL", fresh)
        for before, planned in group:
            after = before + planned
            was, will = _card_price(serve, before, v), _card_price(serve, after, v)
            moved.append(int(was != will))
            got = _d4(
                before,
                after,
                {"p-1": (v,)},
                card_fresh=fresh,
                card_skew=skew,
                source_allowed=kb.kb_source_allowed,
            )
            model.append(got["d4_card_prices_moved"])
    assert sum(moved) == 2, "the invented worlds move two products"
    assert model == moved, "the model counts %s, the card moved %s" % (model, moved)


# ---------------------------------------------------------------------------------
# p29 to p40: own rows, AFTER, a time that is not text, an unreadable staged newest
# ---------------------------------------------------------------------------------


def test_import1_plan_p29_own_row_before_is_not_a_house_row():
    """RED: the card's price before is the import's own row of an earlier apply and
    after it is the newer import row that replaces it: the card count is 0 (an own
    row is not a house row), and so is every other count."""
    t = D4_NOW
    before = [_own("o-0", "v1", SHOP_A, t - DAY)]
    after = [_own("o-1", "v1", SHOP_A, t - HOUR)]
    got = _d4(before, after, {"p1": ("v1",)}, own=("o-0",))
    assert got == _none(), "an own row before moves no count"


def test_import1_plan_p30_shop_of_own_rows_only_is_not_a_house_shop():
    """RED: two house shops and a third whose only row before is the import's own; its
    newer import row's price fails the far test after: the far count is 0 (the third
    shop has no house price), and so is every other count."""
    t = D4_NOW
    house = [
        _row("h-1", "v1", SHOP_A, t - 3 * HOUR),
        _row("h-2", "v1", SHOP_B, t - 3 * HOUR),
    ]
    before = house + [_own("o-0", "v1", SHOP_C, t - DAY)]
    after = house + [_own("o-1", "v1", SHOP_C, t - HOUR, amount=16.0)]
    got = _d4(before, after, own=("o-0",))
    assert got == _none(), "a shop of own rows only has no house price"


def test_import1_plan_p31_own_row_ids():
    """RED: own_row_ids answers the ids that a staging row which wrote an offer names,
    whose last_seen equals that row's stamp as a parsed time (another offset
    included) and whose rung is the import's; a re-observed row, a row of another
    rung, a row no staging row names, a row named by a staging row that wrote
    nothing and one named by a staging row without a stamp are not own."""
    own_row_ids = _name("own_row_ids")
    s0 = D4_NOW - DAY
    staged = [
        _staged("a", s0, ("o-1", "o-2"), s0),
        _staged("b", s0, ("o-3",), s0),
        _staged("c", s0, ("o-4",), s0),
        _staged("d", s0, ("o-5",), s0),
        _staged("e", s0, ("o-6",), None),
    ]
    staged[3]["offers_written"] = 0
    shifted = _offer("o-2", s0)
    shifted["last_seen"] = s0.astimezone(timezone(timedelta(hours=3))).isoformat()
    rows = [
        _offer("o-1", s0),
        shifted,
        _offer("o-3", s0 + HOUR),
        _offer("o-4", s0, rung="operator"),
        _offer("o-5", s0),
        _offer("o-6", s0),
        _offer("h-1", s0),
    ]
    got = sorted(own_row_ids(rows, staged))
    assert got == ["o-1", "o-2"], "the own ids: %s" % ", ".join(got)


def _after_world():
    """The pair's own older row (written by an older staging row) and a house row of
    another pair; one newer record of the pair, and its planned row."""
    t = D4_NOW
    before = [
        _own("o-0", "v1", SHOP_A, t - DAY),
        _row("h-1", "v2", SHOP_B, t - DAY),
    ]
    record = _rec(1, "a", t)
    staging = {PAIR: [_staged("f", t - DAY, ("o-0",), t - DAY)]}
    new = {_sha("a"): [_own("o-1", "v1", SHOP_A, t - HOUR)]}
    return before, record, staging, new


def _after(outcome, new=None):
    """AFTER's ids for the world's record with the outcome given."""
    after_rows = _name("after_rows")
    before, record, staging, planned = _after_world()
    got = after_rows(
        before,
        records=[record],
        outcomes={record.record_sha256: outcome},
        staging_rows=staging,
        new_rows=planned if new is None else new,
    )
    return sorted(row["id"] for row in got)


def test_import1_plan_p32_after_known_adds_and_removes_nothing():
    """RED: a known record leaves BEFORE as it is: its own older row stays and its
    planned row is not added."""
    assert _after("known") == ["h-1", "o-0"], "known changes nothing"


def test_import1_plan_p33_after_pair_newer_adds_and_removes_nothing():
    """RED: a pair_newer record leaves BEFORE as it is."""
    assert _after("pair_newer") == ["h-1", "o-0"], "pair_newer changes nothing"


def test_import1_plan_p34_after_pair_stands_removes_the_own_row():
    """RED: a pair_stands record takes its pair's own older row out and adds
    nothing."""
    assert _after("pair_stands") == ["h-1"], "pair_stands removes, adds nothing"


def test_import1_plan_p35_after_outside_walk_removes_the_own_row():
    """RED: an outside_walk record takes its pair's own older row out and adds
    nothing."""
    assert _after("outside_walk") == ["h-1"], "outside_walk removes, adds nothing"


def test_import1_plan_p36_after_offer_removes_and_adds():
    """RED: an offer record takes its pair's own older row out and adds its planned
    row."""
    assert _after("offer") == ["h-1", "o-1"], "offer removes and adds"


def test_import1_plan_p37_after_planned_id_of_before_or_twice_raises():
    """RED: a planned row whose id stands in BEFORE, or twice among the planned rows,
    raises ValueError."""
    _after("offer")
    t = D4_NOW
    known = {_sha("a"): [_own("h-1", "v1", SHOP_A, t - HOUR)]}
    err = _raised(_after, "offer", new=known)
    assert isinstance(err, ValueError), "a planned id of BEFORE raises ValueError"
    twice = {_sha("a"): [_own("o-1", "v1", SHOP_A, t - HOUR)] * 2}
    err = _raised(_after, "offer", new=twice)
    assert isinstance(err, ValueError), "a planned id given twice raises ValueError"


def test_import1_plan_p38_shop_with_only_pair_stands_keeps_its_newest():
    """RED: a shop whose only record is pair_stands (its pair holds a house row) gains
    no row in AFTER, so its newest time stays and its other size is not left
    behind: every count is 0."""
    t = D4_NOW
    before = [
        _row("h-1", "v1", SHOP_A, t - 8 * HOUR),
        _row("h-2", "v2", SHOP_A, t - 9 * HOUR),
    ]
    record = _rec(1, "a", t - HOUR, variant="v2")
    rows = {("v2", SHOP_A): [_offer("h-2", t - 9 * HOUR, rung="platform_api")]}
    outcomes = _outcomes([record], rows=rows)
    assert outcomes == {_sha("a"): "pair_stands"}, "the pair holds a house row"
    after = _name("after_rows")(
        before,
        records=[record],
        outcomes=outcomes,
        staging_rows={},
        new_rows={_sha("a"): [_own("o-1", "v2", SHOP_A, t - HOUR)]},
    )
    assert _d4(before, after) == _none(), "a shop that gains no row keeps its newest"


def test_import1_plan_p39_a_time_that_is_not_text_raises():
    """RED: a row of BEFORE or of AFTER whose last_seen is given and is not text
    raises ValueError, and its message names the type only."""
    t = D4_NOW
    text = _row("h-1", "v1", SHOP_A, t - HOUR)
    moment = dict(text, id="o-1", last_seen=t - HOUR)
    newest = {SHOP_A: t - HOUR}
    for before, after in (([moment], [moment]), ([text], [text, moment])):
        err = _raised(_d4, before, after, shop_newest=newest)
        assert isinstance(err, ValueError), "a time given as a datetime raises"
        assert "datetime" in str(err), "the message names the type"
        assert SHOP_A not in str(err), "the message names no host"


def test_import1_plan_p40_unreadable_staged_newest_counts_as_after():
    """RED: a staged newest record of the pair that is given and does not read (its
    time or its digest does not read, or it is not a row) counts as at or after the
    record (fail closed): pair_newer."""
    t = NOW
    unreadable = (
        {"record_sha256": _sha("b"), "observed_at": "not a time"},
        {"record_sha256": _sha("b"), "observed_at": None},
        {"record_sha256": None, "observed_at": _text(t - HOUR)},
        "not a row",
        7,
    )
    for i, row in enumerate(unreadable):
        got = _outcomes([_rec(1, "c", t)], newest={PAIR: row})
        assert got == {_sha("c"): "pair_newer"}, "unreadable staged newest %d" % i


def test_import1_plan_q04_reader_word_for_a_row_that_passes():
    """CONTROL: the stored-price step's per-row test, called with no price module, the
    reader's host helper, a clean invented row, a live shop of the served market and
    an empty map of candidates, answers the word the model reads as a pass for the
    pool's check and for the serve check; a row of another market answers
    another word."""
    spf = _spf()
    dh = importlib.import_module(DH)
    row = spf._parse_offer(_row("h-1", "v1", SHOP_A, D4_NOW - HOUR))
    ctx = {"now": D4_NOW, "rows_by_variant": {}}
    for serve in (False, True):
        word = spf._offer_reason(None, dh, row, dict(SHOP_FACTS), ctx, serve)
        assert word == NO_CANDIDATE, "serve %s answers %s" % (serve, word)
    other = dict(row, market="AE")
    word = spf._offer_reason(None, dh, other, dict(SHOP_FACTS), ctx, True)
    assert word != NO_CANDIDATE, "a row of another market passes"
