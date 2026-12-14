"""Home screen editorial-section endpoints (Bundle D Phase 2.5).

Three GET endpoints under `/api/v1/home/*` that power the new editorial
HomeScreen sections shipped in Bundle D Phase 2.F.2:

  /home/savings     — aggregate winner-vs-loser BHD savings for SavingsBanner
  /home/smart-pick  — personalized winner story for SmartPickCard
  /home/trending    — region-aware trending product-pair queries (curated)

All endpoints:
- require auth via `Depends(get_current_user)` (except /trending which is
  auth-optional via `Depends(get_optional_user)` so non-auth users on the
  Splash → Home flow still see region defaults)
- read from `comparisons` rows filtered to `schema_version=2` (Migration
  020 invariant — never include legacy v1 rows that bypassed the
  `_validate_renderable` write-side check)
- cache results in Redis (per-user 5min for smart-pick, per-user 6h
  bust-on-write backstop for savings (#116); global per-region 1h for
  trending)
- return safe defaults / empty-state on degraded data — frontend never
  needs to defensively check for null at top-level

Trending privacy: Approach A (curated JSON at `data/trending_curated.json`)
chosen over Approach B (search_logs k-anonymity aggregation) per the
Bundle D dispatcher direction. Zero PII surface; admin updates list
weekly via PR. See `docs/plans/bundle-d-followups.md` for the Bundle E
followup on Approach B (k-anonymity threshold + PII regex filter).
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import re
from decimal import MAX_EMAX, MAX_PREC, MIN_EMIN, ROUND_HALF_UP, Decimal, localcontext
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.api.auth_routes import get_current_user, get_optional_user
from app.middleware.rate_limiter import limiter
from app.services.cache_service import _redis_get, _redis_set, _redis_offload_enabled
from app.services.database_service import (
    get_admin_supabase_client,
    get_user_supabase_client,
)
from app.services.text_sanitize import dedup_brand_name, strip_score_internals
from app.utils.db_offload import run_db  # M13-05 / #116 ENABLE_SYNC_DB_OFFLOAD
# S81-10 FRAGRANCE-ONLY-GATE (ENABLE_FRAGRANCE_ONLY_GATE): smart pick and trending show
# fragrances only under the flag (a stdlib-only module, module attribute access).
from app.services import category_gate as _category_gate

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/home", tags=["home"])


def _home_savings_aggregate_enabled() -> bool:
    """#116 — ENABLE_HOME_SAVINGS_AGGREGATE, read PER CALL (the
    db_offload.sync_db_offload_enabled idiom). Default OFF => the legacy
    Python-side full_response scan below runs byte-identically; ON => the
    aggregate is computed server-side by the migration-036
    home_savings_aggregate(p_user_id) RPC in one small round trip whose cost
    does not grow with the user's history. Flip in Railway only AFTER
    migrations/036_home_savings_aggregate.sql is applied and verified."""
    return os.getenv("ENABLE_HOME_SAVINGS_AGGREGATE", "").strip().lower() in (
        "true", "1", "yes", "on",
    )


# --- #116 module-local Redis offload dispatches (ENABLE_ASYNC_REDIS_OFFLOAD) --
# Deliberately NOT scs._cache_get_async: that wraps get_cached, which
# JSON-decodes and returns None on a decode failure, while this module does its
# own json.loads inside a try that logs and RECOMPUTES on failure — reusing the
# scs dispatch would double-decode and change the degraded path. Per the
# cache_service.py design note, the dispatch lives HERE and references the
# module-level _redis_get/_redis_set in BOTH branches, so a test patching
# home_routes._redis_get intercepts flag-ON and flag-OFF alike. Flag OFF ->
# inline, no scheduler yield, byte-identical.


async def _redis_get_async(key: str) -> Optional[str]:
    if _redis_offload_enabled():
        return await asyncio.to_thread(_redis_get, key)
    return _redis_get(key)


async def _redis_set_async(key: str, value: str, ex: Optional[int] = None) -> bool:
    if _redis_offload_enabled():
        return await asyncio.to_thread(_redis_set, key, value, ex=ex)
    return _redis_set(key, value, ex=ex)


async def _fetch_savings_aggregate(client, user_id: str) -> tuple[float, int]:
    """#116 — the flag-ON savings round trip: ONE home_savings_aggregate RPC,
    routed through run_db (ENABLE_SYNC_DB_OFFLOAD; inline when OFF). Returns
    (savings_bhd, decisions_count). Raises on RPC failure — the route's caller
    degrades to the empty payload, matching the legacy path's contract."""
    resp = await run_db(
        lambda: client.rpc("home_savings_aggregate", {"p_user_id": user_id}).execute()
    )
    data = resp.data
    if isinstance(data, list):
        row = data[0] if data else {}
    else:
        row = data or {}
    savings = round(float(row.get("savings_bhd") or 0.0), 2)
    count = int(row.get("decisions_count") or 0)
    return savings, count


# -----------------------------------------------------------------------------
# Cache TTLs per dispatcher spec
# -----------------------------------------------------------------------------
# #116 — savings only changes when a comparison is saved or deleted, and both
# writers now bust `home:savings:{user_id}` (history_routes.remove_comparison
# and feedback_service.save_comparison_and_track_cohort), so the TTL is a
# backstop, not the freshness mechanism. Lengthened 5min -> 6h: the old 5min
# TTL forced every active user to re-pay the full aggregate 12x/hour while
# still serving up-to-5-minutes-stale data; bust-on-write serves fresher data
# AND cuts the recompute rate. Worst case on a missed bust (Redis outage during
# the write) is a stale banner until the 6h backstop.
_SAVINGS_TTL_SECONDS = 6 * 60 * 60   # per-user 6h backstop (bust-on-write)
_SMART_PICK_TTL_SECONDS = 5 * 60     # per-user 5min
_TRENDING_TTL_SECONDS = 60 * 60      # global per-region 1h

# Frontend caption gate per dispatcher: hide SavingsBanner when count < 3.
_SAVINGS_BANNER_THRESHOLD = 3

# Curated trending list — Approach A (zero PII surface). Admin updates
# via PR; weekly refresh cadence.
_TRENDING_CURATED_PATH = (
    Path(__file__).resolve().parent.parent.parent
    / "data"
    / "trending_curated.json"
)

# Default region when user/query doesn't specify one.
_DEFAULT_REGION = "bahrain"
_VALID_REGIONS = {"bahrain", "saudi_arabia", "uae", "kuwait", "qatar", "oman"}


def _safe_float(value: Any) -> Optional[float]:
    """Cast jsonb numeric → float, returning None on garbage input."""
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _result_status_supported(full_response: Any) -> bool:
    """B1 (S80, MYEZ-027; an UNFLAGGED reader keyed on the stored stamp, no flag read): a
    row stamped `metadata.result_status` other than `supported_result` is not a decision;
    an unstamped row (every row written before the flip, or a non-dict metadata) counts
    exactly as today. Never keyed on `winner_index`."""
    if not isinstance(full_response, dict):
        return True
    metadata = full_response.get("metadata")
    if not isinstance(metadata, dict) or "result_status" not in metadata:
        return True
    return metadata.get("result_status") == "supported_result"


def _pair_price_sizes_differ(full_response: Any) -> bool:
    """INC-P2 F4 (an UNFLAGGED reader keyed on the stored stamp, no flag read, on
    purpose: a row stored during an ENABLE_PRICE_NOT_LOST window stays skipped after a
    rollback): True when `metadata.pair_price_sizes` is a dict whose `mode` is present
    and is not `same_size` (two prices for different or unknown bottle sizes are not a
    saving). A row without the stamp (every row stored with the flag OFF) reads False,
    exactly as today."""
    if not isinstance(full_response, dict):
        return False
    metadata = full_response.get("metadata")
    if not isinstance(metadata, dict):
        return False
    marker = metadata.get("pair_price_sizes")
    if not isinstance(marker, dict) or "mode" not in marker:
        return False
    return marker.get("mode") != "same_size"


def _price_size_basis_per_ml(full_response: Any) -> bool:
    """PCT-F2 (an UNFLAGGED reader keyed on the stored stamp, no switch read, on purpose: a row
    stored during an ENABLE_SAVINGS_SIZE_TRUTH window keeps its reading after a rollback): True
    only when `metadata.price_size_basis` is a dict whose `mode` is exactly `per_ml` (the two
    stored prices are for two different bottle sizes, so their raw difference is no saving). A
    row without the stamp (every row stored with the switch OFF) reads False, exactly as today."""
    if not isinstance(full_response, dict):
        return False
    metadata = full_response.get("metadata")
    if not isinstance(metadata, dict):
        return False
    basis = metadata.get("price_size_basis")
    return isinstance(basis, dict) and basis.get("mode") == "per_ml"


def _extract_winner_loser_prices(full_response: dict) -> tuple[Optional[float], Optional[float]]:
    """Return (winner_price_bhd, loser_price_bhd) from a renderable v2 row.

    Falls back to (None, None) on any shape gap — the caller filters
    None values out of the aggregate so a single malformed row doesn't
    corrupt the savings total.
    """
    if not isinstance(full_response, dict):
        return (None, None)
    if not _result_status_supported(full_response):
        return (None, None)  # B1: a stamped non-supported row; never via winner_index
    if _pair_price_sizes_differ(full_response):
        return (None, None)  # INC-P2 F4: prices for different bottle sizes are no saving
    products = full_response.get("products") or []
    if not isinstance(products, list) or len(products) < 2:
        return (None, None)
    winner_idx = full_response.get("winner_index")
    if winner_idx not in (0, 1) or isinstance(winner_idx, float):
        return (None, None)
    loser_idx = 1 - winner_idx
    winner_price = (products[winner_idx] or {}).get("price") or {}
    loser_price = (products[loser_idx] or {}).get("price") or {}
    # We only aggregate BHD prices — mixing currencies would require
    # conversion + dilutes the headline. v2 rows in current prod are
    # ~100% BHD per `comparisons` table inspection.
    if winner_price.get("currency") != "BHD" or loser_price.get("currency") != "BHD":
        return (None, None)
    return (_safe_float(winner_price.get("amount")), _safe_float(loser_price.get("amount")))


def _savings_read_parity_enabled() -> bool:
    """SAV-036 - ENABLE_SAVINGS_READ_PARITY, read PER CALL, default OFF. ON: the savings
    readers (/home/savings switch-off path, /profile/monthly-stats) and the smart pick read a
    stored winner_index and amount exactly as migration 036's home_savings_aggregate reads
    them, and round the total half up like its ROUND(..., 2). OFF: today's reading."""
    return os.getenv("ENABLE_SAVINGS_READ_PARITY", "").strip().lower() in (
        "true", "1", "yes", "on",
    )


# SAV-036: migration 036's amount pattern (036:80-83) without its anchors; used with fullmatch
# (a `$` in Python also matches before a final newline) and never on a stripped string (036
# does not trim: a padded amount is skipped there).
_SAVINGS_AMOUNT_RE = re.compile(r"-?[0-9]+(\.[0-9]+)?")


def _stored_winner_index(value: Any) -> Optional[int]:
    """SAV-036: the index as 036 reads it ((full_response ->> 'winner_index') IN ('0', '1')):
    the int 0 or 1 (never a bool, never a float) or the string "0" or "1"; anything else None."""
    if type(value) is int and value in (0, 1):
        return value
    if isinstance(value, str) and value in ("0", "1"):
        return int(value)
    return None


def _stored_bhd_amount(value: Any) -> Optional[Decimal]:
    """SAV-036: an amount as 036 reads it: a JSON number (int, never bool; a finite float) or
    a string that fully matches 036's decimal pattern; anything else None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(str(value)) if math.isfinite(value) else None
    if isinstance(value, str) and _SAVINGS_AMOUNT_RE.fullmatch(value):
        return Decimal(value)
    return None


def _extract_parity_amounts(full_response: Any) -> tuple[Optional[Decimal], Optional[Decimal]]:
    """SAV-036: `_extract_winner_loser_prices` under 036's reading (same gates, same order)."""
    if not isinstance(full_response, dict):
        return (None, None)
    if not _result_status_supported(full_response):
        return (None, None)
    if _pair_price_sizes_differ(full_response):
        return (None, None)
    products = full_response.get("products") or []
    if not isinstance(products, list) or len(products) < 2:
        return (None, None)
    winner_idx = _stored_winner_index(full_response.get("winner_index"))
    if winner_idx is None:
        return (None, None)
    winner_price = (products[winner_idx] or {}).get("price") or {}
    loser_price = (products[1 - winner_idx] or {}).get("price") or {}
    if winner_price.get("currency") != "BHD" or loser_price.get("currency") != "BHD":
        return (None, None)
    return (_stored_bhd_amount(winner_price.get("amount")),
            _stored_bhd_amount(loser_price.get("amount")))


def _parity_savings(rows: list) -> tuple[float, int]:
    """SAV-036: (savings_bhd, decisions_count) of stored rows as 036/057 compute them: a row
    counts when both amounts read; a per_ml row counts and adds 0 (057); each row adds
    max(0, loser - winner) in Decimal; the total is rounded half up to 2 places once."""
    total = Decimal(0)
    count = 0
    # SAV-036: the sum and its one round are exact at any size (not the 28-digit default context).
    with localcontext() as ctx:
        ctx.prec = MAX_PREC
        ctx.Emax = MAX_EMAX
        ctx.Emin = MIN_EMIN
        for row in rows:
            full = row.get("full_response") or {}
            winner, loser = _extract_parity_amounts(full)
            if winner is None or loser is None:
                continue
            count += 1
            if _price_size_basis_per_ml(full):
                continue
            total += max(Decimal(0), loser - winner)
        rounded = total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return float(rounded), count


# =============================================================================
# 1. GET /api/v1/home/savings
# =============================================================================


@router.get("/savings")
@limiter.limit("30/minute")
async def home_savings(
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """Aggregate BHD savings + decision count for SavingsBanner.

    Returns:
        {
          "savings_bhd": float,         # SUM(max(loser_price - winner_price, 0))
          "decisions_count": int,       # COUNT(*) of v2 comparisons
          "threshold_met": bool,        # decisions_count >= 3
        }

    Frontend HIDES the SavingsBanner when `threshold_met=false` —
    avoids "you saved 0 BHD across 1 decision" for new users.

    Cache: per-user Redis, 6h backstop TTL busted on comparison save/delete
    (#116). ~30/min rate limit (defensive — this is a read-only endpoint,
    abuse vector is minimal).
    """
    user_id = current_user["id"]
    cache_key = f"home:savings:{user_id}"

    cached = await _redis_get_async(cache_key)
    if cached:
        try:
            return json.loads(cached)
        except Exception:  # noqa: BLE001 — never let stale cache crash
            logger.warning("[home/savings] stale cache for %s; recomputing", user_id)

    access_token = current_user.get("access_token")
    client = (
        get_user_supabase_client(access_token) if access_token
        else get_admin_supabase_client()
    )

    if _home_savings_aggregate_enabled():
        # #116 flag-ON path — one server-side aggregate round trip (RPC), cost
        # independent of the user's history. Same degraded contract as the
        # legacy path: any DB failure logs and returns the empty payload, 200.
        try:
            total_savings, decisions_count = await _fetch_savings_aggregate(
                client, user_id
            )
        except Exception as exc:  # noqa: BLE001
            logger.error(
                "[home/savings] aggregate RPC failed for %s: %r", user_id, exc
            )
            total_savings, decisions_count = 0.0, 0
        payload = {
            "savings_bhd": total_savings,
            "decisions_count": decisions_count,
            "threshold_met": decisions_count >= _SAVINGS_BANNER_THRESHOLD,
        }
        try:
            await _redis_set_async(
                cache_key, json.dumps(payload), ex=_SAVINGS_TTL_SECONDS
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("[home/savings] cache write failed: %r", exc)
        return payload

    # Flag-OFF fallback — the pre-#116 Python-side scan, kept byte-identical
    # (the SELECT is additionally run_db-routed, inline when
    # ENABLE_SYNC_DB_OFFLOAD is OFF). Unbounded in rows and payload — that is
    # exactly why the aggregate path above exists; do not extend this branch.
    # SAV-036: ENABLE_SAVINGS_READ_PARITY reads the same rows by migration 036's rule (no new SELECT).
    try:
        resp = await run_db(lambda: (
            client.table("comparisons")
            .select("full_response")
            .eq("user_id", user_id)
            .eq("schema_version", 2)
            .execute()
        ))
        rows = resp.data or []
    except Exception as exc:  # noqa: BLE001
        logger.error("[home/savings] DB fetch failed for %s: %r", user_id, exc)
        # Fail-safe — don't 500; degrade to empty.
        rows = []

    if _savings_read_parity_enabled():
        # SAV-036: migration 036's reading of the same rows (index, amounts, half-up total).
        total_savings, decisions_count = _parity_savings(rows)
    else:
        total_savings = 0.0
        decisions_count = 0
        for row in rows:
            winner, loser = _extract_winner_loser_prices(row.get("full_response") or {})
            if winner is None or loser is None:
                # Row has shape gaps (bad winner_index / non-BHD / null amounts):
                # skipped from the aggregate AND from decisions_count. (#116 fixed
                # this comment — the old text claimed skipped rows were "still
                # counted", contradicting the code, whose behaviour is preserved.)
                continue
            decisions_count += 1
            if _price_size_basis_per_ml(row.get("full_response") or {}):
                # PCT-F2 (unflagged, keyed on the stored stamp): two prices for two different bottle
                # sizes count as a decision and add 0 BHD (no query, no column; O(1) on a row read).
                continue
            # max(0, ...) — never frame as negative savings (user chose pricier
            # winner: surfaced as 0 saved on that row, not -BHD).
            total_savings += max(0.0, loser - winner)

    payload = {
        "savings_bhd": round(total_savings, 2),
        "decisions_count": decisions_count,
        "threshold_met": decisions_count >= _SAVINGS_BANNER_THRESHOLD,
    }

    try:
        await _redis_set_async(cache_key, json.dumps(payload), ex=_SAVINGS_TTL_SECONDS)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[home/savings] cache write failed: %r", exc)

    return payload


# =============================================================================
# 2. GET /api/v1/home/smart-pick
# =============================================================================


# Bundle E B4.3b — JSX-wins extension fields for /home/smart-pick.
#
# Keep the truncation budget tight (~140 chars target, 160 hard cap) so the
# verdict_short sentence fits the SmartPickCard footprint per JSX
# HomeScreen.jsx:483-489. The truncate routine prefers word boundaries to
# avoid mid-word chops; the trailing ellipsis is a single Unicode character
# (`…`) so total byte length stays predictable.
_VERDICT_SHORT_TARGET_CHARS = 140
_VERDICT_SHORT_HARD_CAP_CHARS = 160

# Sub-spec extraction: prefer storage/capacity for electronics, size for
# fashion, dosage for supplements, etc. Order matters — first match wins.
# When the source product has none of these keys, return None (frontend
# hides the sub line — per dispatcher rule no fabrication).
_SUB_SPEC_PRIORITY_KEYS = (
    "storage", "capacity", "size", "volume", "dosage",
    "weight", "memory", "ram",
)


def _truncate_verdict_short(text: str) -> Optional[str]:
    """Trim a winner_declaration to ~140 chars on a word boundary.

    Returns None when input is empty / not a string. Returns the full text
    when shorter than the target. Appends a single `…` (Unicode horizontal
    ellipsis) when truncated.
    """
    if not isinstance(text, str):
        return None
    stripped = text.strip()
    if not stripped:
        return None
    if len(stripped) <= _VERDICT_SHORT_TARGET_CHARS:
        return stripped
    # Truncate at last word boundary <= target chars
    cutoff = stripped[:_VERDICT_SHORT_HARD_CAP_CHARS]
    last_space = cutoff.rfind(" ", 0, _VERDICT_SHORT_TARGET_CHARS)
    if last_space <= 0:
        # No space within target window — hard chop at target.
        return cutoff[:_VERDICT_SHORT_TARGET_CHARS].rstrip() + "\u2026"
    return cutoff[:last_space].rstrip() + "\u2026"


def smart_pick_verdict_caption_enabled() -> bool:
    """W4-12 / PO-VERDICT-TRUTH-08 flag reader (default OFF). Read live so a
    Railway flip / monkeypatch takes effect without a restart."""
    return os.environ.get("ENABLE_SMART_PICK_VERDICT_CAPTION", "").strip().lower() in (
        "1", "true", "yes", "on",
    )


def smart_pick_bhd_only_enabled() -> bool:
    """INC-H2 part B flag reader (ENABLE_SMART_PICK_BHD_ONLY, default OFF). The same
    env parsing as smart_pick_verdict_caption_enabled; read live on every call so a
    Railway flip takes effect without a restart."""
    return os.environ.get("ENABLE_SMART_PICK_BHD_ONLY", "").strip().lower() in (
        "1", "true", "yes", "on",
    )


def _smart_pick_not_bhd_pair(winner: dict, loser: dict) -> bool:
    """INC-H2 part B: True when the flag is ON and the pair is not exactly BHD/BHD (the
    savings reader's rule in _extract_winner_loser_prices: no normalisation, so a
    missing, lower-case or padded currency is not BHD). The flag is the FIRST
    statement: flag OFF returns False without reading any currency."""
    if not smart_pick_bhd_only_enabled():
        return False
    winner_price = winner.get("price") or {}
    loser_price = loser.get("price") or {}
    return winner_price.get("currency") != "BHD" or loser_price.get("currency") != "BHD"


def _norm_caption(text) -> str:
    """Casefold + collapse whitespace (the caption-vs-name comparison form)."""
    return " ".join(str(text or "").casefold().split())


def _product_name_forms(product) -> set:
    """The normalised bare `name` and display name (`dedup_brand_name`) of a
    product; empty forms are dropped."""
    p = product if isinstance(product, dict) else {}
    brand = p.get("brand") if isinstance(p.get("brand"), str) else ""
    name = p.get("name") if isinstance(p.get("name"), str) else ""
    return {f for f in (_norm_caption(name), _norm_caption(dedup_brand_name(brand, name))) if f}


_NAME_TOKEN = re.compile(r"[^\W_]+")
_PLUS_SIGN = re.compile("(?<=[^\\W_])[+\uff0b]")  # a NAME plus: glued to a letter/digit (R17)


def _name_tokens(text) -> str:
    """W4-12 (R11 + R13 + R17) \u2014 casefolded word tokens joined by single spaces.
    A "+" (or the fullwidth U+FF0B) GLUED to the preceding letter or digit becomes
    the token "plus" BEFORE the punctuation drop (R13), so "Galaxy S25+" ->
    "galaxy s25 plus" and never collapses into "Galaxy S25". A free-standing
    " + " in prose stays punctuation (R17: "iPad + keyboard" -> "ipad keyboard");
    every other punctuation mark is dropped."""
    return " ".join(_NAME_TOKEN.findall(_PLUS_SIGN.sub(" plus ", str(text or "").casefold())))


def _product_name_token_forms(product) -> set:
    """The token form (`_name_tokens`) of a product's bare `name` and display
    name (`dedup_brand_name`); empty forms are dropped."""
    p = product if isinstance(product, dict) else {}
    brand = p.get("brand") if isinstance(p.get("brand"), str) else ""
    name = p.get("name") if isinstance(p.get("name"), str) else ""
    return {f for f in (_name_tokens(name), _name_tokens(dedup_brand_name(brand, name))) if f}


def _names_only_in(text, loser_forms, winner_forms, shared_forms=()) -> bool:
    """True iff `text` names a LOSER form and no WINNER form. A form matches on
    whole tokens only (no letter or digit on either side, so "air" is not in
    "airy" - R11) and every form is masked LONGEST first (K10); any text that
    names the winner is kept (R11). The callers pass DISTINGUISHING forms only
    (R19), so no form reaches here from both sides. SHARED forms are masked in
    the same longest-first pass but credit NO ONE (R21), so a distinguishing form
    nested inside a shared one (the loser's bare "Air Fryer XL" inside the display
    name "Philips Air Fryer XL" both products carry) is not evidence."""
    sides = {}
    for f in loser_forms:
        sides.setdefault(f, set()).add("l")
    for f in winner_forms:
        sides.setdefault(f, set()).add("w")  # a shared form names BOTH (R11)
    for f in shared_forms:
        sides.setdefault(f, set())  # masked, credits no one (R21)
    found = set()
    for form in sorted(sides, key=lambda f: (len(f), f), reverse=True):
        needle = re.compile(r"(?<![^\W_])%s(?![^\W_])" % re.escape(form))  # whole tokens only (R11)
        text, hits = needle.subn("\x00", text)
        if hits:
            found |= sides[form]
    return "l" in found and "w" not in found


def _names_only_the_loser(text, winner, loser) -> bool:
    """W4-12 (K10 + R11 + R13 + R19 + R21) \u2014 True iff `text` names the LOSER and NOT the winner.

    Evidence is DISTINGUISHING forms only (R19): a name form whose token form
    (`_name_tokens`) is also a token form of the other product is SHARED and is
    evidence for NEITHER side (the bare "Air Fryer" of Ninja and Philips, or
    "Air Fryer" vs "Air-Fryer"). Shared forms are still MASKED in the longest-first
    pass and credit no one (R21), so two products that display the SAME name
    ("Philips Air Fryer XL" as brand '' + name, and as brand "Philips" + name
    "Air Fryer XL") keep a caption naming that name. Names match on whole TOKENS
    only (a loser named "Air" does not match inside "Airy") and are masked
    LONGEST first (K10), so a
    loser whose name contains the winner's ("Galaxy S25 Ultra" vs "Galaxy S25")
    counts as the loser only; any caption that names a distinguishing winner form
    is kept. A glued "+" is the token "plus" (R13/R17), so "Galaxy S25+" and
    "Galaxy S25" stay two names. Only when NO distinguishing form remains on
    either side (identical names, or names differing only by punctuation such as
    "WH-1000XM5" / "WH 1000XM5") does the guard compare the whitespace-normalised,
    punctuation-KEPT forms (`_product_name_forms`, R13), again distinguishing forms
    only, shared ones masked (R21): identical names give no evidence (kept), and
    a punctuation-only name (empty token form) is never evidence (kept)."""
    tokens = _name_tokens(text)
    if not tokens:
        return False
    loser_forms = _product_name_token_forms(loser)
    winner_forms = _product_name_token_forms(winner)
    loser_only, winner_only = loser_forms - winner_forms, winner_forms - loser_forms  # R19
    if loser_only or winner_only:
        return _names_only_in(tokens, loser_only, winner_only, loser_forms & winner_forms)  # R21
    loser_raw = {f for f in _product_name_forms(loser) if _name_tokens(f)}  # R13 safety net
    winner_raw = {f for f in _product_name_forms(winner) if _name_tokens(f)}
    return _names_only_in(_norm_caption(text), loser_raw - winner_raw, winner_raw - loser_raw,
                          loser_raw & winner_raw)  # R21


def _extract_product_sub(full_response: dict, product_idx: int) -> Optional[str]:
    """Pull a short sub-label (e.g. '128GB') from a product's spec map.

    Reads `full_response.specs.products[idx].specs[<priority_key>]` in
    order of _SUB_SPEC_PRIORITY_KEYS; returns the first non-empty value
    stringified. Falls back to None when no priority key has a value
    (frontend hides the sub line — no fabrication).
    """
    if not isinstance(full_response, dict):
        return None
    specs_section = full_response.get("specs")
    if not isinstance(specs_section, dict):
        return None
    products = specs_section.get("products")
    if not isinstance(products, list) or product_idx >= len(products):
        return None
    pd = products[product_idx]
    if not isinstance(pd, dict):
        return None
    specs = pd.get("specs")
    if not isinstance(specs, dict):
        return None
    for key in _SUB_SPEC_PRIORITY_KEYS:
        value = specs.get(key)
        if value is None:
            continue
        # Stringify simple scalars only — never coerce dicts/lists into strings
        if isinstance(value, (str, int, float)):
            s = str(value).strip()
            if s:
                return s
    return None


def _format_updated_at(created_at_iso: Optional[str]) -> str:
    """Format `comparisons.created_at` as a short rel string for the
    SmartPickCard 'Updated …' chip per JSX HomeScreen.jsx:463-465.

    Outputs (server-computed so no clock-skew on device):
      < 1 min  → "Just now"
      < 1 hr   → "Xm ago"
      < 24 hr  → "Xh ago"
      < 7 day  → "Xd ago"
      ≥ 7 day  → "Older"

    NEVER returns raw ISO. Falls back to "Recently" on parse failure
    so the chip is always renderable (never null when the row exists).
    """
    if not isinstance(created_at_iso, str) or not created_at_iso.strip():
        return "Recently"
    from datetime import datetime, timezone
    try:
        # Supabase returns ISO with `Z` suffix or `+00:00`. fromisoformat()
        # supports the latter; coerce `Z` → `+00:00` for Python 3.10 compat.
        iso = created_at_iso.strip()
        if iso.endswith("Z"):
            iso = iso[:-1] + "+00:00"
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        elapsed = (datetime.now(timezone.utc) - dt).total_seconds()
    except Exception:  # noqa: BLE001
        return "Recently"
    if elapsed < 60:
        return "Just now"
    if elapsed < 3600:
        return f"{int(elapsed // 60)}m ago"
    if elapsed < 86400:
        return f"{int(elapsed // 3600)}h ago"
    if elapsed < 86400 * 7:
        return f"{int(elapsed // 86400)}d ago"
    return "Older"


def _select_smart_pick(
    priorities: list[str],
    comparisons: list[dict],
) -> Optional[dict]:
    """Pick the comparison whose winner's strongest dim aligns with the
    user's #1 priority. Falls back to "most recent v2 comparison" if no
    priority/dim match.

    Returns the shaped payload dict (without `reason_key` / `reason_params`
    — caller fills those in based on which branch fired) or None when
    no comparisons are eligible.
    """
    if not comparisons:
        return None

    user_top_priority = (priorities[0] if priorities else "").strip().lower()
    eligible: list[tuple[dict, str]] = []  # (comparison, reason_key)
    parity = _savings_read_parity_enabled()

    for comparison in comparisons:
        full = comparison.get("full_response") or {}
        if not isinstance(full, dict):
            continue
        if not _result_status_supported(full):
            continue  # B1 (Q5, MYEZ-027): a stamped non-supported row is never the smart pick
        if _pair_price_sizes_differ(full):
            continue  # INC-H2 part A (unflagged): a cross-size pair is never the smart pick
        if _price_size_basis_per_ml(full):
            continue  # PCT-F2 (unflagged): a stamped two-size pair is never the smart pick
        winner_idx = full.get("winner_index")
        if parity:
            winner_idx = _stored_winner_index(winner_idx)
        if winner_idx not in (0, 1) or isinstance(winner_idx, float):
            continue
        products = full.get("products") or []
        if len(products) < 2:
            continue
        loser_idx = 1 - winner_idx
        winner = products[winner_idx] or {}
        loser = products[loser_idx] or {}
        winner_price = (winner.get("price") or {}).get("amount")
        loser_price = (loser.get("price") or {}).get("amount")
        if winner_price is None or loser_price is None:
            continue
        if _smart_pick_not_bhd_pair(winner, loser):
            continue  # INC-H2 part B (ENABLE_SMART_PICK_BHD_ONLY): a non-BHD pair is skipped

        # Priority-match check: does the winner's strongest scored dim
        # contain a substring of the user's #1 priority? The scoring is
        # under scoring.dimension_winners — keyed by dim name; the
        # winner appears as the value.
        scoring = full.get("scoring") or {}
        dim_winners = scoring.get("dimension_winners") or {}
        winner_name = f"{winner.get('brand', '')} {winner.get('name', '')}".strip()
        priority_match = False
        if user_top_priority:
            for dim_key, winner_label in dim_winners.items():
                if (
                    winner_label == winner_name
                    and user_top_priority in dim_key.lower()
                ):
                    priority_match = True
                    break

        reason_key = (
            "home.smart_pick.reason.priority_match"
            if priority_match
            else "home.smart_pick.reason.recent_winner"
        )
        eligible.append((comparison, reason_key))

    if not eligible:
        return None

    # Prefer priority-match results; if none matched, take the most-recent
    # eligible row (input order — caller passes desc by created_at).
    chosen = next(
        (c for c, r in eligible if r == "home.smart_pick.reason.priority_match"),
        eligible[0][0],
    )
    reason_key = next(
        (r for c, r in eligible if c is chosen),
        "home.smart_pick.reason.recent_winner",
    )

    full = chosen.get("full_response") or {}
    products = full.get("products") or []
    winner_idx = full.get("winner_index", 0)
    if parity:
        winner_idx = _stored_winner_index(winner_idx)
    loser_idx = 1 - winner_idx
    winner = products[winner_idx]
    loser = products[loser_idx]

    # Bundle E B4.3b — JSX-wins extension fields. Each is null-when-absent
    # so the frontend hides the surround per dispatcher rule.
    category_raw = full.get("category")
    category = category_raw.strip() if isinstance(category_raw, str) and category_raw.strip() else None

    winner_declaration = (
        ((full.get("overview") or {}).get("winner") or {}).get("declaration")
    )
    if smart_pick_verdict_caption_enabled():
        # W4-12 ENABLE_SMART_PICK_VERDICT_CAPTION — factual_verdict.line1, else
        # the score-scrubbed overview reason, else None (reason_key copy); a
        # caption that is just the winner's own name is a tautology -> None.
        _sv2 = full.get("scoring_v2") if isinstance(full.get("scoring_v2"), dict) else {}
        _fv = _sv2.get("factual_verdict") if isinstance(_sv2.get("factual_verdict"), dict) else {}
        _line1 = _fv.get("line1")
        _reason = ((full.get("overview") or {}).get("winner") or {}).get("reason")
        _stripped_reason = strip_score_internals(_reason) if isinstance(_reason, str) else ""
        if isinstance(_line1, str) and _line1.strip():
            _caption = _line1.strip()
        elif _stripped_reason:
            _caption = _stripped_reason
        else:
            _caption = None
        if _caption is not None and _norm_caption(_caption) in _product_name_forms(winner):
            _caption = None
    else:
        _caption = winner_declaration
    verdict_short = _truncate_verdict_short(_caption)
    # W4-12 (UNFLAGGED) — never caption the winner's tile with ONLY the loser's
    # name (the card then renders the reason_key copy).
    if verdict_short is not None and _names_only_the_loser(verdict_short, winner, loser):
        verdict_short = None

    winner_sub = _extract_product_sub(full, winner_idx)
    runner_up_sub = _extract_product_sub(full, loser_idx)

    updated_at = _format_updated_at(chosen.get("created_at"))

    # Bundle E S3 A3 — extract per-product image_url from the source
    # comparison row's `products[*].image_url`. Returns the string when it's
    # a valid http(s) URL; null otherwise (FE renders placeholder primitive).
    # Rejects non-string types defensively (legacy malformed rows can hold
    # ints / dicts / lists; we don't pass through bad shapes).
    def _safe_image_url(product: dict) -> Optional[str]:
        raw = product.get("image_url") if isinstance(product, dict) else None
        if not isinstance(raw, str):
            return None
        stripped = raw.strip()
        if not (stripped.startswith("http://") or stripped.startswith("https://")):
            return None
        return stripped

    return {
        # Legacy fields (one release cycle — same pattern as scoring_v2)
        "comparison_id": chosen.get("id"),
        # W4-12 — one display spelling (the brand is not doubled when the name
        # already carries it); identical to the old concat otherwise.
        "winner_name": dedup_brand_name(winner.get("brand"), winner.get("name")),
        "runner_up_name": dedup_brand_name(loser.get("brand"), loser.get("name")),
        "winner_price_bhd": _safe_float((winner.get("price") or {}).get("amount")),
        "runner_up_price_bhd": _safe_float((loser.get("price") or {}).get("amount")),
        "reason_key": reason_key,
        "reason_params": (
            {"priority": user_top_priority}
            if reason_key == "home.smart_pick.reason.priority_match"
            else {}
        ),
        # Bundle E B4.3b — JSX-driven extension fields (null-when-absent)
        "category": category,
        "updated_at": updated_at,
        "winner_sub": winner_sub,
        "runner_up_sub": runner_up_sub,
        "verdict_short": verdict_short,
        # Bundle E S3 A3 — image_url extension. Null when source comparison
        # was saved before A3 deploy (no image_url on legacy products).
        # FE renders placeholder primitive on null.
        "winner_image_url": _safe_image_url(winner),
        "runner_up_image_url": _safe_image_url(loser),
    }


@router.get("/smart-pick")
@limiter.limit("30/minute")
async def home_smart_pick(
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """Personalized winner story for SmartPickCard.

    Returns:
        {
          "smart_pick": {comparison_id, winner_name, runner_up_name,
                         winner_price_bhd, runner_up_price_bhd,
                         reason_key, reason_params} OR null,
          "empty_state": bool,
          "cta_text_key": str (only when empty_state=true)
        }

    Empty state when user has zero v2 comparisons OR all rows are
    malformed (no winner/loser/prices). Frontend renders the
    "Run your first comparison to unlock personalized picks" copy via
    the `cta_text_key`.

    Priority source (3-tier resolution per dispatcher 2026-05-23 ack):
      1. PRIMARY  — `users.preferences.priorities` (authoritative user-stated
         3-item list from onboarding step 9)
      2. FALLBACK — `users.behavior_profile.dimension_sensitivity` TOP entry
         (computed inference from tab_switch dwell events; for users who
         skipped step 9)
      3. EMPTY STATE — neither set + zero comparisons → empty_state=True

    The `behavior_profile.dimension_sensitivity` is a Dict[str, float]
    keyed by tab name with dwell-time weights — see
    `app/services/behavior_service.py:_compute_dimension_sensitivity`.

    Cache: 5min per-user Redis.
    """
    user_id = current_user["id"]
    cache_key = f"home:smart_pick:{user_id}"

    cached = await _redis_get_async(cache_key)
    if cached:
        try:
            return json.loads(cached)
        except Exception:
            logger.warning("[home/smart_pick] stale cache for %s; recomputing", user_id)

    access_token = current_user.get("access_token")
    client = (
        get_user_supabase_client(access_token) if access_token
        else get_admin_supabase_client()
    )

    # Step 1 — read user's priorities + behavior_profile + recent v2 comparisons
    priorities: list[str] = []
    comparisons: list[dict] = []

    try:
        # Pull both preferences AND behavior_profile in one users SELECT
        # so we have the dimension_sensitivity fallback available without
        # a second round-trip.
        user_resp = (
            client.table("users")
            .select("preferences, behavior_profile")
            .eq("id", user_id)
            .single()
            .execute()
        )
        user_row = user_resp.data or {}
        prefs = user_row.get("preferences") or {}
        if isinstance(prefs, dict):
            raw = prefs.get("priorities") or []
            if isinstance(raw, list):
                priorities = [str(p) for p in raw[:3] if p]
        # Tier 2 fallback per dispatcher 2026-05-23 ack: when
        # preferences.priorities is empty (user skipped onboarding step 9),
        # synthesize a single-element priorities list from the TOP entry
        # of behavior_profile.dimension_sensitivity. Computed from
        # tab_switch dwell events — see behavior_service.py:_compute_dimension_sensitivity.
        if not priorities:
            bp = user_row.get("behavior_profile") or {}
            if isinstance(bp, dict):
                dim_sens = bp.get("dimension_sensitivity") or {}
                if isinstance(dim_sens, dict) and dim_sens:
                    # TOP entry by weight (max float value)
                    try:
                        top_dim, _ = max(
                            ((k, float(v)) for k, v in dim_sens.items() if v is not None),
                            key=lambda kv: kv[1],
                            default=(None, 0.0),
                        )
                        if top_dim:
                            priorities = [str(top_dim)]
                    except Exception as exc:  # noqa: BLE001
                        logger.warning(
                            "[home/smart_pick] dim_sensitivity fallback failed for %s: %r",
                            user_id, exc,
                        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("[home/smart_pick] users prefs read failed for %s: %r", user_id, exc)

    try:
        comp_resp = (
            client.table("comparisons")
            .select("id, full_response, created_at")
            .eq("user_id", user_id)
            .eq("schema_version", 2)
            .order("created_at", desc=True)
            .limit(5)
            .execute()
        )
        comparisons = comp_resp.data or []
    except Exception as exc:  # noqa: BLE001
        logger.error("[home/smart_pick] comparisons read failed for %s: %r", user_id, exc)

    # S81-10 (read per call): under the flag the pick comes from the fragrance rows of
    # the same five-row read only (the query and the cache key are unchanged).
    if _category_gate.fragrance_only_gate_enabled():
        comparisons = [c for c in comparisons if _category_gate.is_live_row(c)]

    pick = _select_smart_pick(priorities, comparisons)

    if pick is None:
        payload = {
            "smart_pick": None,
            "empty_state": True,
            "cta_text_key": "home.smart_pick.empty_cta",
        }
    else:
        payload = {
            "smart_pick": pick,
            "empty_state": False,
        }

    try:
        await _redis_set_async(cache_key, json.dumps(payload), ex=_SMART_PICK_TTL_SECONDS)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[home/smart_pick] cache write failed: %r", exc)

    return payload


# =============================================================================
# 3. GET /api/v1/home/trending
# =============================================================================


_VS_SPLIT_RE = re.compile(r"\s+vs\.?\s+", flags=re.IGNORECASE)


def _split_query_into_a_b(query: str) -> tuple[Optional[str], Optional[str]]:
    """Split a legacy `"X vs Y"` curated string into (a, b).

    Returns (None, None) when the query is malformed (no " vs " separator,
    splits into !=2 non-empty parts). Matches both `vs` and `vs.` case-insensitively.
    """
    if not isinstance(query, str) or not query.strip():
        return (None, None)
    parts = _VS_SPLIT_RE.split(query.strip(), maxsplit=1)
    if len(parts) != 2:
        return (None, None)
    a, b = parts[0].strip(), parts[1].strip()
    if not a or not b:
        return (None, None)
    return (a, b)


def _load_curated_trending() -> dict[str, list[dict]]:
    """Read the curated JSON file. Returns a region → list[entry] map.

    Bundle E B4.3a — entries are pre-split {tag, a, b, view_count} per
    JSX `HomeScreen.jsx:608-651`. For backwards-compat with any pre-Bundle-E
    curated rows that still ship the legacy `{query, view_count}` shape,
    this loader derives {a, b} from the query string and defaults `tag`
    to "Other" when missing. The endpoint then re-assembles a legacy
    `query` + `count` alias so consumers on either shape work.

    Returns an empty dict if the file is missing or malformed — fail-safe
    so a missing file degrades to "no trending items" rather than 500.
    """
    try:
        if not _TRENDING_CURATED_PATH.exists():
            logger.warning(
                "[home/trending] curated JSON missing at %s — returning empty",
                _TRENDING_CURATED_PATH,
            )
            return {}
        with open(_TRENDING_CURATED_PATH, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
        if not isinstance(raw, dict):
            return {}
        cleaned: dict[str, list[dict]] = {}
        for region, entries in raw.items():
            if not isinstance(entries, list):
                continue
            valid_entries = []
            for e in entries:
                if not isinstance(e, dict):
                    continue
                vc = e.get("view_count")
                if not isinstance(vc, int):
                    continue
                tag = e.get("tag")
                a = e.get("a")
                b = e.get("b")
                if isinstance(tag, str) and isinstance(a, str) and isinstance(b, str):
                    # Bundle E shape — already pre-split.
                    valid_entries.append({
                        "tag": tag.strip(),
                        "a": a.strip(),
                        "b": b.strip(),
                        "view_count": vc,
                    })
                    continue
                # Legacy shape — derive {a, b} from query string.
                q = e.get("query")
                if not isinstance(q, str):
                    continue
                derived_a, derived_b = _split_query_into_a_b(q)
                if derived_a is None or derived_b is None:
                    continue
                valid_entries.append({
                    "tag": (tag.strip() if isinstance(tag, str) and tag.strip() else "Other"),
                    "a": derived_a,
                    "b": derived_b,
                    "view_count": vc,
                })
            cleaned[region] = valid_entries
        return cleaned
    except Exception as exc:  # noqa: BLE001
        logger.error("[home/trending] curated JSON load failed: %r", exc)
        return {}


@router.get("/trending")
@limiter.limit("60/minute")
async def home_trending(
    request: Request,
    region: Optional[str] = Query(
        None,
        description="GCC region key (bahrain, saudi_arabia, uae, kuwait, qatar, oman). "
                    "Defaults to bahrain when missing or unrecognized.",
    ),
    user: Optional[dict] = Depends(get_optional_user),  # auth-optional
):
    """Region-aware trending product pairs for TrendingNearYou.

    Returns:
        {
          "trending": [{query, view_count, region}, ...],
          "region": str (the resolved region key),
        }

    Auth-optional: non-authenticated users on the Splash → Home flow
    can still hit this endpoint and see region defaults.

    Region resolution:
      1. `?region=` query param (if in _VALID_REGIONS)
      2. Authenticated user's `preferences.region` (if set)
      3. Default `bahrain`

    Cache: 1h global per region (`home:trending:{region}`). Curated
    JSON is shared across all users in a region — no per-user fan-out.

    PRIVACY: This endpoint serves a CURATED list from
    `data/trending_curated.json`. Zero PII surface — admin updates the
    list weekly via PR. The alternative (k-anonymity aggregation of
    `search_logs`) is logged as Bundle E followup in
    `docs/plans/bundle-d-followups.md`.
    """
    # Resolve region with fallbacks
    resolved_region = (region or "").strip().lower()
    if resolved_region not in _VALID_REGIONS:
        # Try user preference fallback
        if user:
            access_token = user.get("access_token")
            client = (
                get_user_supabase_client(access_token) if access_token
                else get_admin_supabase_client()
            )
            try:
                user_resp = (
                    client.table("users").select("preferences")
                    .eq("id", user["id"]).single().execute()
                )
                user_region = (
                    ((user_resp.data or {}).get("preferences") or {}).get("region") or ""
                ).strip().lower()
                if user_region in _VALID_REGIONS:
                    resolved_region = user_region
            except Exception as exc:  # noqa: BLE001
                logger.warning("[home/trending] user-region fallback read failed: %r", exc)
        # Final fallback
        if resolved_region not in _VALID_REGIONS:
            resolved_region = _DEFAULT_REGION

    # S81-10 (read once per request): under the flag the fragrance entries only, behind
    # their own cache key, so neither mode is ever served the other's 1 h payload.
    _fragrance_only = _category_gate.fragrance_only_gate_enabled()
    if _fragrance_only:
        cache_key = f"home:trending:fragrances:{resolved_region}"
    else:
        cache_key = f"home:trending:{resolved_region}"
    cached = await _redis_get_async(cache_key)
    if cached:
        try:
            return json.loads(cached)
        except Exception:
            logger.warning("[home/trending] stale cache for %s; recomputing", resolved_region)

    curated = _load_curated_trending()
    raw_entries = curated.get(resolved_region) or []
    if _fragrance_only:
        raw_entries = [e for e in raw_entries if _category_gate.is_live_tag(e.get("tag"))]
    # Bundle E B4.3a — JSX-wins shape (tag/a/b/count) + legacy compat fields.
    # Frontend HomeScreen.jsx:608-651 reads tag/a/b/count; the legacy query +
    # view_count survive one release cycle for OTA consumers on the pre-Bundle-E
    # shape (matches the scoring_v2 legacy-key pattern).
    entries = [
        {
            "tag": e["tag"],
            "a": e["a"],
            "b": e["b"],
            "count": e["view_count"],
            "query": f"{e['a']} vs {e['b']}",
            "view_count": e["view_count"],
            "region": resolved_region,
        }
        for e in raw_entries
    ]

    payload = {"trending": entries, "region": resolved_region}

    try:
        await _redis_set_async(cache_key, json.dumps(payload), ex=_TRENDING_TTL_SECONDS)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[home/trending] cache write failed: %r", exc)

    return payload
