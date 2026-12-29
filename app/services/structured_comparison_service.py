"""Structured Comparison Service - Main orchestrator for product comparisons.

Delegates to focused modules:
- price_service: all price fetching, extraction, currency conversion
- rating_service: verified ratings from shopping data
- review_service: review fetching, cleaning, citation cleanup
- fact_check_service: spec/price/review cross-validation
- response_builder: builds the full response dict
"""
import os
import re
import json
import math
import time
import asyncio
import hashlib
import logging
import httpx
import contextvars
from functools import partial
from typing import Optional, List, Dict, Any, Tuple, Callable, Awaitable
from datetime import datetime, timedelta
from urllib.parse import urlparse, quote_plus

from app.services.extraction_service import (
    parse_product_query,
    canonicalize_category,
    classify_category_from_text,
    classify_category_llm,
    extract_specs,
    extract_price,
    extract_price_from_training_data,
    extract_reviews,
    generate_comparison,
    get_specs_cache_key,
    get_price_cache_key,
    get_reviews_cache_key,
    was_cohort_block_active,
    COMPARISON_GENERATION_ERROR,
    GCC_REGIONS
)
from app.services.database_service import get_user_demographics
from app.services.serper_service import search_product_prices, search_price_organic, search_web
from app.services.cache_service import (
    get_cached,
    _redis_offload_enabled,
    set_cached,
    # Issue #53 — a genuine persist must be able to DELETE the `nogenuine:`
    # sentinel that a prior dead-end resolution wrote.
    delete_cached,
    record_tier15_attempt,
    record_tier15_hit,
    record_price_outcome,
    # Faithful-Results Task 1.3 — negative-cache for structural genuine-BH gaps.
    get_negative_cache,
    set_negative_cache,
    # Task 1.6 — cache hit-rate observability counter.
    record_cache_observability,
)
from app.services.drug_database_service import find_matching_drugs, format_drug_context
from app.utils.db_offload import run_db  # M13-05 / #115 ENABLE_SYNC_DB_OFFLOAD
from app.utils.redis_offloop import run_redis_offloop  # S77 ENABLE_PRICE_PATH_REDIS_OFFLOOP
from app.utils.prompt_sanitizer import sanitize_prompt_input  # FANOUT-STARVE FY9 (no cycle)
from app.utils.db_guard import note_if_guard_refusal  # INC-T1d: a 054 / 055 guard refusal made visible
from app.utils import typed_text
from app.utils.typed_text import typed_text_tag
from app.services.scoring_service import get_scoring_service, MISSING_SCORE
from app.services.scoring_service import (  # W4-7 Part B / Part C readers
    confidence_single_computation_enabled,
    factcheck_shopping_key_enabled,
)
from app.services.api_budget_service import (
    has_budget, record_usage, record_failure, record_success,
    is_circuit_closed,
    # W1-3 — the OpenAI preflight breaker (ENABLE_LLM_PREFLIGHT_BREAKER).
    llm_preflight_breaker_enabled,
)
# COST-METER (#66): the per-request OpenAI usage ledger (bound at each compare
# entry, recorded at guarded_llm_create, summarised into metadata.openai).
from app.services.openai_pricing import start_openai_ledger, summarize_openai_ledger
from app.services import firecrawl_service, scrapedo_service
# S81-04 SPEND-BREAKER (ENABLE_LLM_SPEND_BREAKER): the compare-entry lane check,
# reached through the module attribute (a test patch sees every call).
from app.services import llm_spend_breaker as _llm_spend_breaker
# S81-06 ANTHROPIC-ROUTER: the consent gate at both entries, the request scope
# bind, the active-provider preflight (module attribute: a test patch sees it).
from app.services import llm_router as _llm_router
# S81-10 FRAGRANCE-ONLY-GATE (ENABLE_FRAGRANCE_ONLY_GATE): the post-resolve decision,
# run only when a route passed its pre-consume decision (a stdlib-only module).
from app.services import category_gate as _category_gate
# INC-R1 RESOLVE-OR-ASK (ENABLE_PRODUCT_RESOLVER): the explicit-pair resolver, reached
# through the module attribute (a test patch sees every call).
from app.services import product_resolver as _product_resolver
# INC-TYPO1 TYPO-CORRECTION (ENABLE_TYPO_CORRECTION): a name typed one letter off, corrected to the
# one stored product before the INC-R1 hook (module attribute: a test patch sees every call).
from app.services import typo_correction as _typo_correction
# R-W18 (W1-8c) — the SLOW-MISS threshold keys on the same inner ceiling the
# adapters clamp to. adapter_timeouts imports nothing from app (no cycle).
from app.services.adapter_timeouts import adapter_inner_ceiling
# Session 70 OAI_OBS R3.1 — the R-W18 exception-text scrubber lives in the leaf
# log_scrub (shared with serper_service / extraction_service, which cannot
# import this module without a cycle). Re-exported under its old name, so the
# call sites below and `scs._safe_exc` in tests resolve unchanged.
from app.services.log_scrub import safe_exc as _safe_exc


# WS-G G3 — per-attempt provider TRACE (backend observability ONLY; metadata,
# NOT a user surface; ALWAYS-ON, $0). The render scrapers
# (`_firecrawl_scraper`/`_scrapedo_scraper`) are MODULE-LEVEL coroutines with no
# `self`, so the request-scoped collector reaches them via a ContextVar bound at
# compare_from_text(_streaming) init. The service ALSO holds the same list on
# `self._provider_attempts` (the canonical store attached into source_trace at
# build time). The seam is strictly additive: when no collector is bound (a
# scraper called outside a compare run, e.g. a direct unit test) recording is a
# silent no-op — byte-identical to today's behavior.
_PROVIDER_ATTEMPTS_CTX: "contextvars.ContextVar[Optional[List[Dict[str, Any]]]]" = \
    contextvars.ContextVar("provider_attempts", default=None)

# Cheap substring markers of a Cloudflare / anti-bot interstitial. A render that
# returns a body containing any of these is a wall, not a genuine "no price on
# the page" miss — the whole point of G3 is to tell those two apart per domain.
_CF_INTERSTITIAL_MARKERS = (
    "just a moment...",
    "checking your browser",
    "cloudflare",
    "cf-ray",
    "cf_chl",
    "you have been blocked",
    "enable javascript and cookies",
    "attention required",
    "captcha",
    "px-captcha",
    "access denied",
    # OU-3 (bh-source-intelligence Wave 5) — Akamai Bot-Manager fingerprints.
    # sephora.me /bh-en serves "Server: AkamaiGHost" + a "Reference #..." access-
    # denied body when a non-BH datacenter IP is blocked. Adding these lets
    # _detect_cf_interstitial flag detected_cf=True in metadata.source_trace for
    # an Akamai block (today a 403 Akamai page records cf_block only via the
    # status branch, with detected_cf=False on the body axis). Harmless when
    # ENABLE_SCRAPEDO_SUPER is OFF (the default) — the sephora.me requires_super row is
    # filtered out of routing, so no Akamai render is attempted; this is purely
    # observability for the gated super-render path.
    "akamaighost",
    "reference #",
)


def _detect_cf_interstitial(html: Optional[str]) -> bool:
    """True iff `html` looks like a Cloudflare/anti-bot interstitial (cheap
    case-insensitive substring scan). Empty/None HTML -> False (no body to scan;
    the status code carries that signal instead)."""
    if not html or not isinstance(html, str):
        return False
    low = html.lower()
    return any(m in low for m in _CF_INTERSTITIAL_MARKERS)


def _record_provider_attempt(
    *,
    provider: str,
    url: str,
    retailer_domain: str,
    status: int,
    cost: int,
    outcome: str,
    html_kb: int,
    detected_cf: bool,
    elapsed_ms: int,
) -> None:
    """Append one strictly-additive provider-attempt record to the request-scoped
    collector bound on the ContextVar. No-op when nothing is bound (never raises;
    never changes a scraper's return value)."""
    bucket = _PROVIDER_ATTEMPTS_CTX.get()
    if bucket is None:
        return
    bucket.append({
        "provider": provider,
        "url": url,
        "retailer_domain": retailer_domain,
        "status": status,
        "cost": cost,
        "outcome": outcome,
        "html_kb": html_kb,
        "detected_cf": detected_cf,
        "elapsed_ms": elapsed_ms,
    })


def _reset_provider_attempts_context() -> None:
    """Clear any bound provider-attempt collector (used by tests + a defensive
    reset; production binds a fresh list per request via `_init_provider_attempts`)."""
    _PROVIDER_ATTEMPTS_CTX.set(None)


# Bundle C § 2e A.4.5 — comparison_quality detector. Returns one of
# 'normal' / 'weak' / 'weird' so the verdict prompt + frontend can adjust
# framing WITHOUT triggering a UI banner (per critical rule #1). The
# 'weird' label only fires on the three hard triggers from spec § 2e:
#   1. Cross-category (category_used mismatch).
#   2. Post-fallback >50% spec coverage gap on either product.
#   3. Price spread >= 10x order of magnitude.
# 'weak' is reserved for the softer signal: pre-fallback >50% spec gap
# (means Tier 2/3 still has a chance to fill).
_EXPECTED_SPEC_FIELD_COUNT = {
    "electronics": 6, "supplements": 5, "fragrances": 6, "fashion": 5,
    "skincare": 5, "haircare": 5, "makeup": 6, "grocery": 5, "other": 4,
}


def _product_category(p):
    return (p.get("category_used") or p.get("category") or "").strip().lower()


# WS-3d / Wave-3c — the per-domain sitemap-mechanism price fetcher. Each
# mechanism="sitemap" registry row (bolo.bh, boutiqaat.com) has its OWN $0
# discovery+parse adapter (own products-sitemap index READ + plain curl of the
# PDP). The prefetch loop dispatches by `s.domain` so adding a sitemap source is
# a one-line map entry — never a second hardcoded fetcher call. An unmapped
# sitemap domain → None (graceful; the cascade continues to honest pending).
# Built lazily inside the helper because the fetcher symbols are imported lower in
# this module (the price-service import block) than this module-level definition.
def _sitemap_price_fetchers() -> dict:
    return {
        "bolo.bh": fetch_bolo_price,
        "boutiqaat.com": fetch_boutiqaat_price,
    }


def _sitemap_fetch_coro(domain: str, full_name: str, currency: str):
    """Return the awaitable price-fetch for a sitemap-mechanism `domain` (its own
    $0 adapter), or None when the domain has no registered adapter (graceful —
    the row simply contributes nothing rather than crashing the gather)."""
    fetcher = _sitemap_price_fetchers().get((domain or "").replace("www.", "").strip().lower())
    return fetcher(full_name, currency) if fetcher else None


# Codex HIGH-4 — PER-SOURCE adapter timeout. The bolo+boutiqaat (sitemap) and
# nasser (json_api) speculative adapters are gathered together, but a SINGLE
# outer `wait_for(gather(...), timeout=3.0)` discards a COMPLETED fast source
# (e.g. bolo at 12.5 BHD) when a SLOW sibling (e.g. boutiqaat) overruns. Wrapping
# each coro with its OWN timeout makes a slow source resolve to None instead of
# collapsing the whole gather, so a fast source's valid result always survives.
# Cold-BH-tolerant (review gate-fix): bolo/boutiqaat are bahrain-tier curl sources
# (BH_REGISTRY_CURL_TIMEOUT=10s/hop) and nasser's inner GET is 8s — a 3.0s per-source
# cap silently DISCARDED a genuine-but-cold BH price (the exact thing this branch
# exists to surface). 10.0 covers a cold single hop AND bounds a pathological
# redirect chain, while a FAST source still resolves early (the fast-survives
# property is independent of the value). The coros start at PREFETCH KICKOFF (before
# the ~6s serper overlap), so a 10s-from-kickoff cap lands well inside the 15s
# Phase-1 price cap.
_ADAPTER_TIMEOUT = 10.0


async def _timeout_none(
    make_coro, timeout: float = _ADAPTER_TIMEOUT, label: str = "adapter"
):
    """Await an adapter coro with a per-source timeout; return None on
    timeout/error so a slow adapter never discards a fast sibling's valid result.
    Cancels the underlying coro on timeout (asyncio.wait_for semantics) — no
    orphan GET.

    Codex MEDIUM (re-review) — `make_coro` is a ZERO-ARG FACTORY, NOT an
    already-created coroutine. The factory is invoked INSIDE this task body, so
    the underlying adapter coroutine is not created until this `_timeout_none`
    task actually starts running. When the prefetched gather is cancelled BEFORE
    this task body runs (no-escalation / genuine-Tier-1 short-circuit →
    `_cancel_prefetched_direct`), the factory is never called, so no orphan
    coroutine object is ever created (no "coroutine was never awaited"
    RuntimeWarning, no un-drained coroutine). With an EAGER coro the inner coro
    existed before the task ran and leaked on a pre-run cancellation.

    W1-8 (LS-CONCURRENCY-LIMITS-03) — the drop is NAMED. `make_coro` is a
    zero-arg lambda factory, so `make_coro.__name__` is '<lambda>' and carries
    nothing: the adapter family has to be passed in as `label`. A TIMEOUT and an
    adapter ERROR are logged distinctly — a timeout is the LOAD signal, an
    exception is a bug — at INFO, because a cold Bahraini source with no listing
    is not a warning. The success path stays silent.

    NOTE on telling the two branches apart (Fable review): since CPython 3.11
    `asyncio.TimeoutError IS the builtin TimeoutError` (measured on the pinned
    3.12.9), so the first branch also catches a `TimeoutError` an adapter raised
    itself, and `type(exc).__name__` in the ERROR branch can literally be
    "TimeoutError". The two lines are still unambiguous, but only because they
    are discriminated by their PREFIX — ": TIMEOUT after" vs ": ERROR " — never
    by the substring "TIMEOUT" alone. A test that greps for "TIMEOUT" anywhere
    in the message cannot tell them apart and pins nothing.

    DO NOT widen the catch to `BaseException`: `asyncio.CancelledError` derives
    from BaseException (measured on the pinned CPython 3.12.9:
    `issubclass(asyncio.CancelledError, Exception)` is False), so `except
    Exception` is what lets `_cancel_prefetched_direct` actually cancel the ~18
    speculative prefetch tasks. Catching BaseException here would convert every
    cancellation into a `None` return and make the prefetch cancel a no-op.

    R-W18 (W1-8c/W1-8d, logging only — every return value is unchanged):
    the await is timed with time.monotonic(). A TimeoutError is a wrap
    `TIMEOUT after <elapsed>s` only when elapsed >= timeout - 0.05; one the
    adapter raised itself earlier is `ERROR TimeoutError (adapter-raised)` (a
    bug, not load). A None arriving at/after adapter_inner_ceiling() - 0.5 is a
    `SLOW-MISS after <elapsed>s` — the signature of an inner fetch timeout the
    adapter swallowed. Fast misses and every hit stay silent; cancellation is
    still never caught, so it stays unlogged. The ERROR text goes through
    `_safe_exc` (URL userinfo/query stripped, one line, <= 200 chars)."""
    _t0 = time.monotonic()
    try:
        result = await asyncio.wait_for(make_coro(), timeout)
    except asyncio.TimeoutError:
        _elapsed = time.monotonic() - _t0
        if _elapsed >= timeout - 0.05:
            # The load signal this unit exists to expose.
            logger.info(f"[ADAPTER DROP] {label}: TIMEOUT after {_elapsed:.2f}s")
        else:
            # Raised by the adapter itself, well inside the wrap: a bug.
            logger.info(f"[ADAPTER DROP] {label}: ERROR TimeoutError (adapter-raised)")
        return None
    except Exception as exc:  # noqa: BLE001 — any adapter error → drop
        # An adapter exception is a BUG, never a load signal — keep it
        # distinguishable from the timeout above.
        logger.info(f"[ADAPTER DROP] {label}: ERROR {type(exc).__name__}: {_safe_exc(exc)}")
        return None
    if result is None:
        _elapsed = time.monotonic() - _t0
        if _elapsed >= adapter_inner_ceiling() - 0.5:
            logger.info(f"[ADAPTER DROP] {label}: SLOW-MISS after {_elapsed:.2f}s")
    return result


def _retrieve_prefetch_outcome(fut: "asyncio.Future") -> None:
    """Done-callback: mark a speculative prefetch gather's outcome retrieved.

    A cancel()-requested _GatheringFuture finishes with
    set_exception(CancelledError) (CPython gather, even with
    return_exceptions=True); nothing awaits it after _cancel_prefetched_direct
    drops it, so asyncio would report 'exception was never retrieved' at GC.
    Logging-only: no await, no result change.

    Precondition: every future this is attached to is a gather created with
    ``return_exceptions=True`` (every ``_prefetched_direct`` entry in
    ``_get_price``), so a child's exception is already consumed as a result
    and the ONLY exception this can retrieve is that cancel-requested
    CancelledError: it never swallows a real error. A cancelled future is
    skipped (``.exception()`` would raise CancelledError on it)."""
    if not fut.cancelled():
        fut.exception()


def _count_finished(scraper, box: list):
    """R-W18 fixer (W1-8b, adversary defect 2) — wrap a fan-out scraper so the
    Tier-1.5 call site knows how many FINISHED (returned or raised) before a
    budget cancel. Returns / raises exactly what `scraper` does; a
    cancellation (BaseException, not Exception) is never counted, so it stays
    pending. Logging only: fan_out sees the identical results."""
    async def _counted(product):
        try:
            result = await scraper(product)
        except Exception:
            box[0] += 1
            raise
        box[0] += 1
        return result
    return _counted


def _fire_and_forget(coro, label: str) -> None:
    """Thin wrapper around `app.utils.async_utils.fire_and_forget`.

    Originally introduced 2026-05-22 (M6 audit) for the
    scoring/personalization writeback paths in this file. Bundle D 2.B.6
    extracted the implementation to `app.utils.async_utils` so the 22
    fire-and-forget sites in `app/api/*.py` can reuse the same pattern
    without re-defining the helper per file. This name is preserved
    locally so existing call sites in this module keep their import.
    """
    from app.utils.async_utils import fire_and_forget
    fire_and_forget(coro, label)


def spec_confidence_cache_enabled() -> bool:
    """True iff the derived spec-citation-confidence map is persisted WITH the
    cached specs so the citation layer runs on WARM traffic (issue #107,
    default OFF).

    Without it the citation check is computed on a cold extract and lost on the
    7d cache write (`_get_specs` writes the cache BEFORE attaching
    `_search_snippets`), so every warm hit scores citations against an empty
    snippet list: specs_verified=0 / specs_likely=0 on all cached comparisons,
    and everything downstream (reliability scoring, the specs confidence pill)
    scores against a constant. Read PER CALL from os.getenv (the
    price_service.exact_gate_enabled idiom) so Railway can flip it without a
    restart; default OFF is byte-identical to f2481b9.
    """
    return os.getenv("ENABLE_SPEC_CONFIDENCE_CACHE", "").strip().lower() in (
        "true", "1", "yes", "on",
    )


def behavior_profile_rebuild_enabled() -> bool:
    """D22c PROFILE-SELECT (S81-G7): True iff ENABLE_BEHAVIOR_PROFILE_REBUILD is
    truthy (default OFF). Read PER CALL, as the first statement of
    `_update_behavior_profile`. ON repoints the two phantom-column selects of the
    profile write at live columns (the comparisons category / products inside
    `full_response`, the user_events `event_data`); OFF is byte-identical."""
    return os.getenv("ENABLE_BEHAVIOR_PROFILE_REBUILD", "").strip().lower() in (
        "true", "1", "yes", "on",
    )


#: D22c: the ON selects of `_update_behavior_profile` (PostgREST JSON-path
#: aliases deliver the keys behavior_service reads).
_PROFILE_COMPARISON_COLUMNS_V2 = (
    "category_used:full_response->>category_used, products:full_response->products, created_at"
)
_PROFILE_EVENT_COLUMNS_V2 = "event_type, metadata:event_data"


def _profile_rows_v2(comparisons: Any, events: Any) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """D22c (ON only): a comparisons row whose `products` is not a list gets [],
    an events row whose `metadata` is not a dict gets {} (a NULL `event_data` or
    `full_response` must not raise inside behavior_service); non-dict rows drop."""
    comparison_rows = []
    for row in comparisons or []:
        if isinstance(row, dict):
            fixed = dict(row)
            if not isinstance(fixed.get("products"), list):
                fixed["products"] = []
            comparison_rows.append(fixed)
    event_rows = []
    for row in events or []:
        if isinstance(row, dict):
            fixed = dict(row)
            if not isinstance(fixed.get("metadata"), dict):
                fixed["metadata"] = {}
            event_rows.append(fixed)
    return comparison_rows, event_rows


#: Transient per-request keys that must never be persisted by the enriched
#: specs re-cache. `_spec_citation_confidence` is deliberately NOT here — it is
#: the derived map #107 persists across the cache (same lifecycle as
#: `_field_confidence`).
_TRANSIENT_SPEC_KEYS = ("_search_snippets", "_cached", "_cache_source")


def _strip_transient_spec_keys(specs: Dict[str, Any]) -> Dict[str, Any]:
    """Build the persistable enriched-specs payload (issue #107 extraction of
    the inline re-cache comprehension — behaviour identical)."""
    return {k: v for k, v in (specs or {}).items() if k not in _TRANSIENT_SPEC_KEYS}


def _resolve_citation_confidence(
    raw_specs: Dict[str, Any], search_snippets: List[str]
) -> Dict[str, str]:
    """Issue #107 — resolve per-field citation confidence for the fact-check
    pass.

    Flag ON: prefer the `_spec_citation_confidence` map persisted with the
    cached specs (computed at extract time against THAT request's snippets —
    scoring this request's citations against another request's snippets is
    impossible by construction). Falls back to computing from the popped
    `_search_snippets` for the cold path and any legacy cache entry written by
    the OLD shape — a legacy entry therefore degrades to 'unverified' (absent),
    never to a default that reads as verified.

    Flag OFF: exactly today's call, byte-identical.
    """
    if spec_confidence_cache_enabled():
        cached_map = raw_specs.get("_spec_citation_confidence")
        if isinstance(cached_map, dict) and cached_map:
            return cached_map
    return verify_spec_citations(raw_specs, search_snippets)


def _phase1_completely_failed(pd: Dict[str, Any]) -> bool:
    """H6 (audit 2026-05-22): True when a product's Phase 1 fetches all came
    back as None — i.e., asyncio.gather caught exceptions for BOTH specs AND
    price. Distinct from 'got data but it's poor quality' (specs={} or
    price={'amount': None, ...}) which still lets scoring proceed.

    Used by compare_from_text + compare_from_text_streaming to bail out
    when both products satisfy this — otherwise scoring would run with
    all-MISSING_SCORE and the deterministic tie-break would always elect
    product_0 as a fake winner.
    """
    return pd.get("specs") is None and pd.get("price") is None


async def _resolve_pair_category(products, selected_category, parser_path=False):
    """A3/A4 — resolve the AUTHORITATIVE pair category for the sync + stream
    paths (single source of truth so both paths stay in lockstep).

    The "effective detection" depends on the input PATH (FIX-1):

    - ``parser_path=True`` (the q= path): ``products[i]["category"]`` is the LLM's
      FULL-CONTEXT judgment from ``parse_product_query`` and is AUTHORITATIVE.
      ``classify_category_from_text(names)`` is only a FALLBACK for when the LLM
      said "other" — so a blunt category WORD inside a name (``is_supplement_query``
      'iron'/'vitamin', or a 'skin'/'food' synonym) can NOT override the LLM
      ("Tefal steam iron" stays electronics, not supplements).
    - ``parser_path=False`` (explicit_pair / vision): the per-product ``category``
      field is only the deterministic ``classify_category_from_text`` stub (no real
      LLM judgment), so NAME detection drives; the stub is consulted only when the
      names are blind (a no-op, since stub == det).

    Then, regardless of path, the precedence ladder is:
      1. effective detection wins, overriding a conflicting real chip (``switched=True``);
      2. else a real chip is honored;
      3. else (blind detection + no chip) escalate to the bounded A2b GPT-mini classifier.

    Returns ``(category_used, category_switched, original_category)``.
    """
    product_names = [p.get("search_query") or p.get("name") for p in products]
    combined = " ".join(n for n in product_names if n)
    llm_cat = canonicalize_category(products[0].get("category")) if products else "other"
    name_cat = classify_category_from_text(combined)
    sel = canonicalize_category(selected_category) if selected_category else None

    if parser_path:
        # q= path: parse_product_query already classified with FULL context, so its
        # category (including a deliberate "other") is the final word. We do NOT
        # fall back to a blunt name keyword (that's the FIX-1 bug: "Lock and Lock
        # food container" -> the LLM's "other", not grocery) and do NOT re-escalate
        # to A2b (the LLM already decided). The chip can only re-flag a switch.
        det = llm_cat
        if det != "other":
            category_used = det
            category_switched = bool(sel and sel != "other" and sel != det)
        elif sel and sel != "other":
            # LLM abstained ("other") AND the user set a real chip -> honor the chip.
            category_used = sel
            category_switched = False
        else:
            category_used = "other"
            category_switched = False
        original_category = selected_category if category_switched else None
        return category_used, category_switched, original_category

    # explicit_pair / vision: the per-product field is only the deterministic
    # classify stub, so NAME detection drives; the stub is consulted as a fallback
    # when names are blind (a no-op since stub == name_cat), then A2b escalation.
    det = name_cat if name_cat != "other" else llm_cat
    if det != "other":
        category_used = det
        category_switched = bool(sel and sel != "other" and sel != det)
    elif sel and sel != "other":
        category_used = sel
        category_switched = False
    else:
        category_used = await classify_category_llm(product_names)
        category_switched = False
    original_category = selected_category if category_switched else None
    return category_used, category_switched, original_category


def attach_data_freshness_notice(result: Dict[str, Any]) -> Dict[str, Any]:
    """M18 PO-fact-check-10 — give Bundle E § Decision 7's designed notice a
    PRODUCER. ``is_data_freshness_shaky`` shipped 2026-05-13 with zero
    production callers, so the all-bad-signals state (0 verified specs both
    sides, price unverified, sentiment unknown) reached users with no notice.

    Reads both products' fact_check off ``metadata.fact_check`` (the builder
    always emits ``product_0``/``product_1`` there) and attaches the boolean
    under ``metadata.data_freshness_shaky``. Purely ADDITIVE (a new metadata
    key; no existing consumer changes — the FE types fact_check as
    ``Record<string, any>`` and reads nothing yet), so unflagged, same
    category as M13-44. Defensive: never raises, returns the result dict
    unchanged when the fact_check legs are absent (e.g. a direct
    build_comparison_response caller that predates the metadata block).
    """
    try:
        meta = result.get("metadata")
        if not isinstance(meta, dict):
            return result
        fc = meta.get("fact_check")
        if not isinstance(fc, dict):
            return result
        legs = [fc.get("product_0"), fc.get("product_1")]
        if not all(isinstance(leg, dict) for leg in legs):
            return result
        meta["data_freshness_shaky"] = is_data_freshness_shaky(legs)
    except Exception as e:  # noqa: BLE001 — a notice must never break a response
        logger.warning("[fact-check] data_freshness notice attach failed: %s", e)
    return result


def _apply_gpt_review_aggregate_fallback(result: Dict[str, Any]) -> None:
    """A5/FIX-2 — last-resort rating fallback: when NO real rating provider
    produced a rating but the reviews dict carries a GPT-extracted
    ``average_rating``, promote it BUT flag it honestly.

    Mutates ``result`` in place. The promoted rating is a GPT ESTIMATE, so we set
    ``rating_derived=True`` AT THE SOURCE (every downstream guard — _safe_rating,
    the overview/reviews projections, scoring _dim_value/_dim_reviews, AND the SSE
    intermediate reviews event — then treats it as not-authoritative) and NULL the
    ``review_count`` (the reviews dict's ``total_reviews`` is an LLM estimate, not a
    real count). No-op unless rating is missing AND a valid 1.0–5.0 average exists.

    Extracted from _fetch_product_data so the provenance contract is unit-testable
    against the REAL code (not an inlined copy)."""
    if result.get("rating") is None and result.get("reviews") and isinstance(result["reviews"], dict):
        avg = result["reviews"].get("average_rating")
        if avg is not None:
            try:
                avg_float = round(float(avg), 1)
                if 1.0 <= avg_float <= 5.0:
                    result["rating"] = avg_float
                    result["rating_derived"] = True
                    result["review_count"] = None
                    result["rating_verified"] = False
                    result["rating_source"] = {
                        "name": "Aggregated from reviews", "url": None,
                        "extract_method": "gpt_review_aggregate", "confidence": "low",
                    }
            except (ValueError, TypeError):
                pass


async def _cancel_profile_task(task) -> None:
    """I5.6 lever-2: cleanly cancel the early-started behavior/demographics fetch
    task on an early-return path (INSUFFICIENT_DATA / stream timeout) so no
    orphaned coroutine is left pending. Awaits the cancellation and swallows
    CancelledError (plus any error the fetch itself raised) — both fetches are
    already individually fail-soft (_fetch_behavior_profile returns None on error,
    get_user_demographics likewise), so there is nothing to surface here."""
    if task is None:
        return
    task.cancel()
    try:
        await task
    except (asyncio.CancelledError, Exception):
        pass


def _product_price_amount(p):
    price = p.get("price")
    if isinstance(price, dict):
        amt = price.get("amount")
    else:
        amt = price
    try:
        amt = float(amt) if amt is not None else None
    except (TypeError, ValueError):
        return None
    return amt if (amt is not None and amt > 0) else None


def _product_spec_coverage(p):
    """Return (filled_count, expected_count) for the product's specs."""
    specs = p.get("specs") or {}
    if not isinstance(specs, dict):
        return 0, 1
    cat = _product_category(p) or "other"
    expected = _EXPECTED_SPEC_FIELD_COUNT.get(cat, _EXPECTED_SPEC_FIELD_COUNT["other"])
    # Count non-empty, non-N/A spec values.
    filled = sum(
        1 for v in specs.values()
        if v not in (None, "", "N/A", "n/a") and not (isinstance(v, str) and not v.strip())
    )
    return filled, max(expected, 1)


# Bundle C § 2f A.4.7 — Tier 2 spec fallback.
# Fires AFTER Tier 1 + smart-fallback when NON_NEGOTIABLE schema fields
# remain blank. Each missing field gets one targeted Serper + GPT-mini
# extract, in parallel via asyncio.gather, with strict wall budgets:
#   - 4s outer asyncio.wait_for (spec § 2f)
#   - 0.5s per-field budget (spec § 2f) — but parallel gather lets all
#     fields share the 4s wall, so per-field is enforced via wait_for
#     on each task.
# Silent omission per § 2h on timeout/failure — NO exception escapes.
_TIER2_WALL_SECONDS = 4.0
_TIER2_PER_FIELD_SECONDS = 3.5  # near-full wall; gather lets fields share


def _no_fabrication_blocks_refill(stage: str, specs_so_far: Optional[dict] = None) -> bool:
    """UNIT D1 — True iff ENABLE_SPECS_NO_FABRICATION must veto a spec refill.

    WHY THIS LIVES UNDER THE A3 FLAG. ``ENABLE_SPECS_NO_FABRICATION`` is ONE
    semantic contract — "a spec field ships only when a snippet said so" — not
    a per-function switch. A3 (``extraction_service.specs_no_fabrication_enabled``)
    enforces it at ``extract_specs``: an uncited field is DROPPED instead of
    stamped ``"N/A"``, and the dict carries ``_evidence_limited``. But all three
    downstream refill tiers test ``not specs_so_far.get(f) or ... in ("N/A","")``,
    which is TRUE for A3's principled omission exactly as it is for an "N/A" —
    so each tier read the omission as a gap and refilled it through its own
    ungated LLM call. A second flag would let the two halves disagree and ship
    a guard that guards nothing; this is the same promise, kept end to end.

    WHY (b) SKIP AT ALL THREE SITES, not (a) a no-fabrication refill prompt:

      * Tier 3 (``extract_specs_synthesized``) — (a) is IMPOSSIBLE. The call
        takes no snippet context at all; pure training-data synthesis is its
        entire mechanism, so there is nothing to cite and no prompt wording
        that could make it citable.
      * Tier 2 and smart-fallback (``extract_specs_targeted``) — both DO carry
        fresh snippets, but the helper returns ``{field: value}`` only: it has
        no ``<field>_source`` channel, and the merge sites here write the value
        straight into the specs dict. A prompt-level "cite or omit" contract
        with no citation returned is unverifiable — ``verify_spec_citations``
        would have nothing to check — and it would break the invariant A3's
        dict is FOR: that every field present in it carries a snippet citation.
        Adding that channel means forking a third prompt plus changing
        ``openai_service``'s return filter, i.e. a refactor of the very
        monolith this unit is told to touch minimally. Skipping keeps the
        guarantee exact and the diff two lines per site.

    WHY THE FLAG IS THE GATE AND ``_evidence_limited`` IS ONLY READ. The marker
    is the honest signal for a dict A3 just produced, and it is logged here for
    exactly that reason. It cannot be the gate: specs are cached 7 days, so
    right after a Railway flip the live dicts are PRE-flip ones carrying "N/A"
    stamps and no marker — gating on the marker would leave that whole TTL
    refilling fabrications under a flag that promises none. Under the flag,
    every blank in a spec sheet is uncited by construction, marker or not.

    Read per call via A3's ``os.getenv`` helper — never cached at import — so
    Railway can flip it without a restart (house rule 1). Flag OFF returns
    False before anything else happens, so the cascade is byte-identical.
    """
    from app.services.extraction_service import specs_no_fabrication_enabled

    if not specs_no_fabrication_enabled():
        return False
    logger.info(
        "[specs] no-fabrication guard skipped the %s refill "
        "(evidence_limited=%s)",
        stage,
        bool((specs_so_far or {}).get("_evidence_limited")),
    )
    return True


async def _spine_specs_or_empty(
    brand: str, name: str, variant: Optional[str], category: str
) -> Dict[str, str]:
    """UNIT D2 — spine-known spec fields for this product, or ``{}``.

    A thin, crash-proof seam between the specs path and
    ``spec_spine_service``. ``spine_specs_for`` already gates on
    ``ENABLE_SPEC_SPINE`` (read per call), restricts itself to fragrances and
    swallows its own failures; this wrapper exists so the import stays local
    (the spine pulls in ``price_service``'s identity machinery, and the specs
    path must not grow an import-time dependency on it) and so a spine that
    somehow raises still cannot break a comparison. Flag OFF: ``{}``, and the
    caller is byte-identical to main.
    """
    try:
        from app.services.spec_spine_service import spine_specs_for

        return await spine_specs_for(brand, name, variant, category)
    except Exception:  # noqa: BLE001 — the spine is an optimisation, never a dependency
        logger.warning("[specs] spine lookup failed for %s %s", brand, name, exc_info=True)
        return {}


def _spine_covered_fields(spine_specs: Dict[str, str]) -> set:
    """The schema fields a spine hit actually answered (not the ``_source``
    companions), i.e. exactly what ``extract_specs`` no longer needs to ask
    for."""
    return {k for k in spine_specs if not k.endswith("_source")}


def _detect_subtype(brand: str, name: str, category: str):
    """Resolve the product subtype id (e.g. ``electronics.tv``) for a product.

    Mirrors what ``_build_specs_prompt`` does when choosing the prompt's field
    list, so the fill tiers filter non-negotiables by the SAME subtype the
    prompt was written against (#59). Returns ``None`` on any failure, which
    makes ``non_negotiable_fields_for`` fall back to the plain category list.
    """
    try:
        from app.services.product_type_router import detect_product_type

        return detect_product_type(f"{brand} {name}".strip(), category)
    except Exception:  # noqa: BLE001 — never let subtype detection break a fill tier
        return None


async def tier2_fill_non_negotiables(
    *,
    brand: str,
    name: str,
    variant,
    category: str,
    specs_so_far: dict,
) -> dict:
    """Bundle C § 2f A.4.7 — Tier 2 targeted fill for non-negotiable
    schema fields still blank after Tier 1 + smart-fallback.

    Returns a dict of {field: value} for fields successfully filled.
    Empty dict on no-op (all non-negotiables already filled) or on
    timeout/failure. NEVER raises — silent omission per § 2h.

    Wall-budget contract:
      - 4s outer asyncio.wait_for hard cap.
      - Runs targeted GPT extract per missing field in parallel.
      - Fires ONLY when at least one non-negotiable is blank — common
        happy-path comparisons skip Tier 2 entirely (zero added wall).
    """
    from app.services.extraction_service import non_negotiable_fields_for

    # #59 — resolve the subtype so fields this product cannot physically have
    # (a TV's battery / rear_camera) are not chased. Each such field would cost
    # one Serper search plus one GPT call here, on every comparison, forever.
    non_negotiable = non_negotiable_fields_for(category, _detect_subtype(brand, name, category))
    if not non_negotiable:
        return {}  # 'other' category + unknown categories have no non-negotiables

    # Identify still-missing non-negotiables (Tier 1 + smart-fallback already ran).
    missing = [
        f for f in non_negotiable
        if not specs_so_far.get(f) or specs_so_far.get(f) in ("N/A", "")
    ]
    if not missing:
        return {}  # Happy path — all non-negotiables already filled.

    # UNIT D1 — under ENABLE_SPECS_NO_FABRICATION these blanks are A3's
    # evidence-omissions, and this tier's per-field refill returns no citation
    # to justify overwriting them. See _no_fabrication_blocks_refill().
    if _no_fabrication_blocks_refill("tier2", specs_so_far):
        return {}

    full_name = f"{brand} {name} {variant or ''}".strip()

    async def _fill_one_field(field: str):
        """Fire one Serper search + targeted GPT extract for a single field.
        Returns {field: value} on success, {} on failure/timeout/empty
        response. NEVER raises."""
        try:
            from app.services.serper_service import search_web
            from app.services import openai_service as _openai_svc

            query = f"{full_name} {field.replace('_', ' ')} specifications"
            search_results = await search_web(query, num_results=3)
            snippets = []
            for hit in (search_results.get("organic") or [])[:3]:
                snippet = hit.get("snippet", "")
                if snippet:
                    snippets.append(snippet)
            context = "\n".join(snippets)
            if not context:
                return {}
            result = await _openai_svc.extract_specs_targeted(
                brand=brand,
                name=name,
                variant=variant,
                category=category,
                fields=[field],
                context=context,
            )
            if result and isinstance(result, dict):
                val = result.get(field)
                if val and val not in ("N/A", ""):
                    return {field: val}
            return {}
        except Exception:  # noqa: BLE001 — silent omission per § 2h
            return {}

    async def _run_all():
        # Parallel gather — all fields race within the 4s wall.
        tasks = [_fill_one_field(f) for f in missing]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        merged = {}
        for r in results:
            if isinstance(r, dict):
                merged.update(r)
        return merged

    try:
        return await asyncio.wait_for(_run_all(), timeout=_TIER2_WALL_SECONDS)
    except asyncio.TimeoutError:
        logger.info(
            f"[TIER2_FALLBACK] timeout filling {missing} for {brand} {name}"
        )
        return {}
    except Exception as e:  # noqa: BLE001 — never escape
        logger.warning(f"[TIER2_FALLBACK] error: {e}")
        return {}


# Bundle D Task 2.B.4 (A.4.8) — Tier 3 GPT-4o batched synthesis fallback.
# Fires AFTER Tier 1 + smart-fallback + Tier 2 when non-negotiable schema
# fields STILL remain blank. Last-resort: a single batched gpt-4o call
# (priority="high" via model_router) synthesizes all still-missing fields
# from the model's training knowledge in one round-trip — no Serper, no
# per-field fan-out. Marked confidence='tier3_synthesis' so downstream
# fact-check / trust validation can flag these values as inferred.
#
# Wall budget: 3s outer asyncio.wait_for (per spec § 2f).
# Cost guard: ONE gpt-4o call per product (vs Tier 2's per-field-mini fan-out).
#   Single call typical cost is ~$0.001-0.005 with priority="high" routing;
#   only fires when both Tier 1 + Tier 2 failed (rare on warm cache, more
#   likely on cold-cache niche products).
# Silent omission per § 2h on timeout/failure — NO exception escapes.
_TIER3_WALL_SECONDS = 3.0


async def tier3_synthesize_non_negotiables(
    *,
    brand: str,
    name: str,
    variant,
    category: str,
    specs_so_far: dict,
) -> dict:
    """Bundle D A.4.8 — Tier 3 batched GPT-4o synthesis for non-negotiable
    schema fields still blank after Tier 1 + smart-fallback + Tier 2.

    Returns a dict of {field: value} for fields successfully filled by
    GPT-4o synthesis. Empty dict on no-op (all non-negotiables already
    filled) or on timeout/failure. NEVER raises — silent omission per § 2h.

    Differs from Tier 2:
      - ONE GPT call per product (Tier 2 = N calls, one per field).
      - Uses gpt-4o (priority='high' via model_router) — better synthesis
        from training data; Tier 2 uses gpt-4o-mini for speed.
      - NO Serper search — pure training-data synthesis.
      - Marks each filled field as confidence='tier3_synthesis' so trust
        validation can treat it as inferred rather than retrieved.
    """
    from app.services.extraction_service import non_negotiable_fields_for
    from app.services.model_router_service import model_router

    # #59 — same subtype filter as Tier 2. This tier costs a gpt-4o call, so
    # chasing an impossible field is the single most expensive no-op in the
    # spec cascade.
    non_negotiable = non_negotiable_fields_for(category, _detect_subtype(brand, name, category))
    if not non_negotiable:
        return {}

    missing = [
        f for f in non_negotiable
        if not specs_so_far.get(f) or specs_so_far.get(f) in ("N/A", "")
    ]
    if not missing:
        return {}

    # UNIT D1 — this tier has NO evidence channel (no Serper, no snippets), so
    # every value it returns is the training-data fallback the flag forbids.
    # It cannot be made citation-or-omit; under the flag it must not run.
    if _no_fabrication_blocks_refill("tier3", specs_so_far):
        return {}

    full_name = f"{brand} {name} {variant or ''}".strip()

    async def _synth_call():
        from app.services import openai_service as _openai_svc

        # Single batched call — list all missing fields in one prompt.
        model = await model_router.get_model(priority="high")
        return await _openai_svc.extract_specs_synthesized(
            brand=brand,
            name=name,
            variant=variant,
            category=category,
            fields=missing,
            model=model,
        )

    try:
        result = await asyncio.wait_for(_synth_call(), timeout=_TIER3_WALL_SECONDS)
        if not result or not isinstance(result, dict):
            return {}
        filled = {}
        for field in missing:
            val = result.get(field)
            if val and val not in ("N/A", ""):
                filled[field] = val
        return filled
    except asyncio.TimeoutError:
        logger.info(
            f"[TIER3_SYNTH] timeout synthesizing {missing} for {brand} {name}"
        )
        return {}
    except AttributeError as e:
        # extract_specs_synthesized may not exist yet on openai_service in
        # some test fixtures — log + skip cleanly rather than crash.
        logger.warning(f"[TIER3_SYNTH] openai_service missing helper: {e}")
        return {}
    except Exception as e:  # noqa: BLE001 — never escape
        logger.warning(f"[TIER3_SYNTH] error: {e}")
        return {}


def comparison_quality_v2_enabled() -> bool:
    """M18 PO-verdict-text-09 / PO-prompts-02 — ENABLE_COMPARISON_QUALITY_V2
    (default OFF, read PER CALL so Railway flips take effect without a
    restart). When ON:
      - Rule 2 (post-fallback spec-coverage gap) returns the honest
        sparse-data label 'weak' instead of 'weird', so 'weird' fires only
        on genuinely suspect pairings (cross-category, 10x price spread) —
        the docstring contract it always claimed. Measured OFF: 'weird' was
        the modal label on real traffic (14/15 recorded rows, incl. TOM FORD
        vs TOM FORD and iPhone 16 vs iPhone 17 Pro), purely from thin
        early-pipeline data.
      - The orchestrator feeds the computed quality into the verdict prompt
        (verdict_comparison_quality below) so the model may hedge honestly
        on thin evidence instead of being ordered to 'Be DECISIVE'
        unconditionally.
    OFF = byte-identical legacy behaviour (weird on sparse data; verdict
    prompt always 'normal')."""
    return os.getenv("ENABLE_COMPARISON_QUALITY_V2", "false").strip().lower() == "true"


def _classify_comparison_quality(
    *,
    cat_a: str,
    cat_b: str,
    spec_coverage_a: float,
    spec_coverage_b: float,
    price_a: float,
    price_b: float,
) -> str:
    """Bundle C § 2e — explicit-args classifier (test-bundle-c contract).

    Used by unit tests that want to drive the classifier with already-
    computed coverage ratios + prices. detect_comparison_quality() is
    the products-list orchestration entry point and delegates here.
    """
    # Rule 1: cross-category → weird.
    if cat_a and cat_b and cat_a.strip().lower() != cat_b.strip().lower():
        return "weird"
    # Rule 3: 10x+ price spread → weird (boundary inclusive per spec).
    if price_a is not None and price_b is not None and price_a > 0 and price_b > 0:
        lo, hi = min(price_a, price_b), max(price_a, price_b)
        if hi / lo >= 10.0:
            return "weird"
    # Rule 2: >50% missing on either side. Legacy (flag OFF): 'weird' — the
    # M18 PO-verdict-text-09 defect (sparse data is NOT a suspect pairing).
    # V2 (flag ON): the honest sparse-data label 'weak'.
    _sparse_label = "weak" if comparison_quality_v2_enabled() else "weird"
    if spec_coverage_a is not None and spec_coverage_a < 0.5:
        return _sparse_label
    if spec_coverage_b is not None and spec_coverage_b < 0.5:
        return _sparse_label
    # Soft signal: under 0.85 coverage on either side → weak (gives Tier 2/3 room).
    if (spec_coverage_a is not None and spec_coverage_a < 0.85) or (
        spec_coverage_b is not None and spec_coverage_b < 0.85
    ):
        return "weak"
    return "normal"


def detect_comparison_quality(products, post_fallback=False) -> str:
    """Bundle C § 2e — classify a comparison as normal / weak / weird.

    `post_fallback=True` signals that the 3-tier spec fallback has already
    run, so any remaining missing-spec gap is structural rather than fixable.
    Defaults to False so callers in pre-Phase-2 paths get the softer 'weak'
    label instead of jumping straight to 'weird'.

    Returns 'normal' for happy-path comparisons; spec § 2e detector triggers
    are intentionally conservative — 'weird' must reflect a genuinely
    suspect pairing, never just sparse early-pipeline data.

    M18 PO-verdict-text-09: the legacy Rule 2 violated that contract —
    post-fallback coverage <50% returned 'weird', making sparse data the
    MODAL trigger on real traffic. Under ENABLE_COMPARISON_QUALITY_V2 the
    gap returns 'weak' (honest sparse-data label); flag OFF keeps the
    legacy 'weird' byte-identically.
    """
    if not products or len(products) < 2:
        return "normal"

    # Rule 1: cross-category (category_used mismatch) → weird.
    cats = [_product_category(p) for p in products]
    if cats[0] and cats[1] and cats[0] != cats[1]:
        return "weird"

    # Rule 3: 10x+ price spread → weird (only when both prices present).
    p0 = _product_price_amount(products[0])
    p1 = _product_price_amount(products[1])
    if p0 is not None and p1 is not None:
        lo, hi = min(p0, p1), max(p0, p1)
        if lo > 0 and hi / lo >= 10.0:
            return "weird"

    # Rule 2: post-fallback spec coverage check. Either product < 50% filled.
    # Legacy (flag OFF) → 'weird'; V2 (ENABLE_COMPARISON_QUALITY_V2) → 'weak',
    # because a thin spec pipeline is missing DATA, not a suspect PAIRING.
    if post_fallback:
        _sparse_label = "weak" if comparison_quality_v2_enabled() else "weird"
        for p in products:
            filled, expected = _product_spec_coverage(p)
            if filled / expected < 0.5:
                return _sparse_label

    # Soft signal: pre-fallback heavy spec gap → weak (gives Tier 2/3 room).
    for p in products:
        filled, expected = _product_spec_coverage(p)
        if filled / expected < 0.5:
            return "weak"

    return "normal"


def verdict_comparison_quality(product_data) -> str:
    """M18 PO-prompts-02 — the data-quality signal the orchestrator feeds
    into the verdict prompt (generate_comparison → build_verdict_prompt).

    Prod hardcoded comparison_quality='normal' at every verdict call site,
    so the weird off-ramp was dead code and 'Be DECISIVE' applied even when
    half the evidence was missing. Under ENABLE_COMPARISON_QUALITY_V2 this
    returns detect_comparison_quality(post_fallback=True) — the SAME signal
    the response builder already ships to the FE in scoring_v2 — so the
    prompt and the payload finally agree: 'weird' injects the non-forced
    framing, 'weak' injects the thin-evidence hedging clause.

    Flag OFF (default) returns 'normal' — byte-identical to the legacy
    hardcode. Defensive: never raises (a classifier bug must not kill the
    verdict), degrades to 'normal'.
    """
    if not comparison_quality_v2_enabled():
        return "normal"
    try:
        return detect_comparison_quality(product_data, post_fallback=True)
    except Exception as e:  # noqa: BLE001 — signal is advisory, never fatal
        logger.warning("[VERDICT_QUALITY] detect failed (%s) — using 'normal'", e)
        return "normal"


# Phase 2A.1 — env-gated per-stage timing instrumentation.
# Read once per process (cache_var lookup in hot path is O(1) attribute access).
# Process restart picks up env changes; tests can reset via `scs._DEBUG_STAGE_TIMINGS = None`.
_DEBUG_STAGE_TIMINGS = None


def _debug_timings_enabled() -> bool:
    """Cached env var lookup. Read once per process to avoid os.environ
    hits in the hot path. Process restart picks up env changes."""
    global _DEBUG_STAGE_TIMINGS
    if _DEBUG_STAGE_TIMINGS is None:
        _DEBUG_STAGE_TIMINGS = os.environ.get("DEBUG_STAGE_TIMINGS", "false").lower() == "true"
    return _DEBUG_STAGE_TIMINGS


def _price_cache_bust_enabled() -> bool:
    """I5.1 (Bundle B S2) — diagnostic probe flag scoped to PRICE only.

    When `PRICE_CACHE_BUST=true`, `_get_price` force-misses BOTH the Redis price
    cache and the L2 DB price read so the Tier-1.5 escalation re-runs
    deterministically (F1.7 §3: cached Tier-3 estimates otherwise short-circuit
    the routing probe). Specs/reviews caches are untouched — they gate on the
    unchanged `nocache` arg — so the wall still fits the 30s cap.

    Read FRESH each call (NOT process-cached like _debug_timings_enabled) so a
    probe session can flip the env mid-run without a redeploy. MUST be off
    (unset/false) in normal operation — this is evidence-gathering, not runtime.
    """
    return os.environ.get("PRICE_CACHE_BUST", "false").lower() == "true"


async def _cache_get_async(key: str):
    """Scraping audit 2026-07-08 (PR1) — offload the BLOCKING Upstash REST GET off the
    single asyncio event loop when ENABLE_ASYNC_REDIS_OFFLOAD is on, so a warm compare's
    ~6-8 guaranteed cache reads don't head-of-line-stall every other concurrent request.

    Dispatch lives HERE (not in cache_service) and references the module-level `get_cached`
    in BOTH branches, so a test that patches `structured_comparison_service.get_cached` still
    intercepts it. Flag OFF -> `return get_cached(key)` runs synchronously to completion with
    NO scheduler yield -> byte-identical to the pre-change direct call (same value, ordering,
    fail-open). Flag ON -> asyncio.to_thread runs the identical sync command in the default
    executor (the same idiom the scraper adapters already use); the sync `redis_client`
    (pooled httpx.Client) is thread-safe and each Upstash command is a stateless POST."""
    if _redis_offload_enabled():
        return await asyncio.to_thread(get_cached, key)
    return get_cached(key)


async def _cache_set_async(key: str, value, ttl):
    """M13-06 — the WRITE mirror of _cache_get_async. A warm streaming compare
    performs ~10 blocking Upstash SET round trips (specs + price cache writes) that
    were ALL inline on the event loop; the offload dispatch previously covered only
    the 4 reads. References the module-level `set_cached` in BOTH branches so a test
    patching structured_comparison_service.set_cached still intercepts it. Flag OFF
    -> `set_cached(...)` runs synchronously to completion with NO scheduler yield ->
    byte-identical to the pre-change direct write (the return value is unused at
    every call site). Flag ON -> asyncio.to_thread runs the identical stateless
    Upstash POST in the default executor."""
    if _redis_offload_enabled():
        return await asyncio.to_thread(set_cached, key, value, ttl)
    return set_cached(key, value, ttl)


def _negcache_genuine_invalidation_enabled() -> bool:
    """Issue #53 — True iff a GENUINE price persist also DELETES that key's
    `nogenuine:` sentinel (default OFF).

    The sentinel (`nogenuine:{price_cache_key}`, 30d) records a STRUCTURAL
    genuine-BH dead-end so the expensive Tier-1.5 cascade is not re-run. Nothing
    in `app/` has ever deleted one, so a genuine price resolved LATER (typically
    by an off-clock `nocache=True` writer — the warmer, seed_zyte_luxury, the
    nightly eval — which is exactly the mode that SKIPS the sentinel read) banks
    7d at L1/L2 and leaves the 30d claim standing. On day 8 both genuine entries
    lapse, the negcache read fires again, and the day-0 estimate is served for
    another ~23 days even though a genuine BH source was proven reachable.

    Dark by default because clearing the sentinel un-suppresses the scrape
    cascade for that key: flag ON trades finite Serper/Firecrawl budget for a
    correct price. Read PER CALL from ``os.getenv`` (copying
    ``price_service.exact_gate_enabled``) so Railway can flip it without a
    restart; with the flag OFF the delete is never even attempted, so the write
    path is byte-identical to before the change.
    """
    return os.getenv("ENABLE_NEGCACHE_GENUINE_INVALIDATION", "").strip().lower() in (
        "true", "1", "yes", "on",
    )


async def _cache_delete_async(key: str):
    """Issue #53 — the DELETE mirror of _cache_set_async / _cache_get_async.

    References the module-level `delete_cached` in BOTH branches so a test
    patching structured_comparison_service.delete_cached still intercepts it.
    Offload flag OFF -> `delete_cached(...)` runs synchronously to completion
    with NO scheduler yield (the return value is unused at the call site); ON ->
    asyncio.to_thread runs the identical stateless Upstash POST off the loop.
    """
    if _redis_offload_enabled():
        return await asyncio.to_thread(delete_cached, key)
    return delete_cached(key)


async def _provider_gate_ok_async(provider: str) -> bool:
    """M13-06 — one BATCHED off-loop read of a render provider's breaker+budget
    gate (was two separate inline blocking Upstash GETs per render candidate:
    is_circuit_closed(p) AND has_budget(p)). Flag OFF -> both run inline, evaluated
    left-to-right exactly as before (byte-identical, incl. has_budget's short-
    circuit when the breaker is open). Flag ON -> ONE asyncio.to_thread runs both
    off the loop. Deliberately NOT memoised across calls: a breaker trip / budget-
    out must short-circuit the very next render candidate, so a stale cached 'ok'
    would leak paid render spend — the offload already removes the event-loop
    stall, which is this finding's cost."""
    if _redis_offload_enabled():
        return await asyncio.to_thread(
            lambda: is_circuit_closed(provider) and has_budget(provider)
        )
    return is_circuit_closed(provider) and has_budget(provider)


# Wave-2 B1.1b (chokepoint R8b) — a module-level counter of cache-read identity
# rejections so the read-chokepoint blast radius is MEASURABLE (the display side
# already stamps guard_rejected -> a response_builder metadata diag; the cache
# read has no response object, so we count + log here). Never resets; read for
# diagnostics only.
_CACHE_READ_REJECTED_COUNT = 0


def cache_read_whole_request_enabled() -> bool:
    """INC-X1: ENABLE_CACHE_READ_WHOLE_REQUEST, read per call (house idiom)."""
    return os.getenv("ENABLE_CACHE_READ_WHOLE_REQUEST", "false").strip().lower() in ("true", "1", "yes", "on")


def cache_read_text_diff_log_enabled() -> bool:
    """INC-X1: ENABLE_CACHE_READ_TEXT_DIFF_LOG, read per call (house idiom)."""
    return os.getenv("ENABLE_CACHE_READ_TEXT_DIFF_LOG", "false").strip().lower() in ("true", "1", "yes", "on")


def _x1_text_diff_line(verdict_fn, ok, reason, ruled_whole, today, whole, title, category,
                       site, cache_key) -> None:
    """INC-X1 (ENABLE_CACHE_READ_TEXT_DIFF_LOG): the verdict of the text that does NOT rule, with the
    twin-guard refusal record unbound for that one call (no counter, no `cache_read_rejected` line);
    when the two verdicts differ, ONE names-only line. Never raises, never changes the verdict."""
    try:
        token = _ps_mod._M1CR_REFUSALS.set(None)
        try:
            other_ok, other_reason = verdict_fn(today if ruled_whole else whole, title, category)
        finally:
            _ps_mod._M1CR_REFUSALS.reset(token)
        if bool(other_ok) == bool(ok):
            return
        if ruled_whole:
            t_ok, t_reason, w_ok, w_reason = other_ok, other_reason, ok, reason
        else:
            t_ok, t_reason, w_ok, w_reason = ok, reason, other_ok, other_reason
        cap = _ps_mod._MATCH_INPUT_CAP
        keyhash = (hashlib.sha256(cache_key.encode("utf-8")).hexdigest()[:12]
                   if isinstance(cache_key, str) else "-")
        logger.info(
            "[PRICE] cache_read_text_diff ruled=%s site=%s keyhash=%s cat=%s today_ok=%s "
            "today_reason=%s whole_ok=%s whole_reason=%s today=%r whole=%r title=%r",
            "whole" if ruled_whole else "today", site or "-", keyhash, category,
            bool(t_ok), "-" if t_ok else (t_reason or "not_exact"),
            bool(w_ok), "-" if w_ok else (w_reason or "not_exact"),
            today[:cap], whole[:cap], title[:cap] if isinstance(title, str) else title,
        )
    except Exception:  # noqa: BLE001 - a log-only line never fails or changes a cache read
        pass


def _cache_price_identity_ok(cached: Any, brand: str, name: str, category: str, *,
                             variant: Any = None, site: Optional[str] = None,
                             cache_key: Optional[str] = None) -> bool:
    """Coverage review D — REVALIDATE a cache READ against the request identity before
    serving it. A poisoned legacy entry (a wrong variant written under the request key
    before the gate, or by a raw-write bypass) is otherwise served for the full TTL with
    no re-check. Returns False (→ caller treats as a miss + re-resolves) when the cached
    price carries a TITLE that does NOT match the request. A title-less cached price is
    served (benign — nothing to verify, don't over-invalidate). No-op when the gate is OFF.

    Wave-2 B1.1b: delegates to the SHARED backstop_identity_verdict — the SAME
    decision the display chokepoint is_price_showable runs, so read==display parity
    is structural (one helper, never two drifting pairs). Flag-OFF that helper is the
    exact legacy pair (_backstop_identity_ok and not _category_type_added), so this
    stays byte-identical until ENABLE_VARIANT_DESCRIPTOR_AXES is flipped.

    INC-X1: ENABLE_CACHE_READ_WHOLE_REQUEST on judges the whole request
    (`_shopping_cache_key_or(brand, name, variant, ...)`, the text selection and the cache write
    use) instead of brand and name. ENABLE_CACHE_READ_TEXT_DIFF_LOG on (log only) also asks the
    other text and logs ONE `cache_read_text_diff` line when the two verdicts differ; that verdict
    leaves no counter, no refusal record and no rejected line. Both off: as before."""
    global _CACHE_READ_REJECTED_COUNT
    try:
        from app.services.price_service import (
            exact_gate_enabled, backstop_identity_verdict,
        )
    except Exception:  # noqa: BLE001
        return True
    if not exact_gate_enabled() or not isinstance(cached, dict):
        return True
    title = cached.get("title") or cached.get("name")
    if not title:
        return True
    query_name = f"{brand} {name}".strip()
    whole_on = cache_read_whole_request_enabled()
    diff_on = cache_read_text_diff_log_enabled()
    today_name = whole_name = query_name
    if (whole_on or diff_on) and isinstance(variant, str) and variant.strip():
        whole_name = _shopping_cache_key_or(brand, name, variant, today_name)
    if whole_on:
        query_name = whole_name
    ok, reason = backstop_identity_verdict(query_name, title, category)
    if not ok:
        _CACHE_READ_REJECTED_COUNT += 1
        logger.info("[PRICE] cache_read_rejected (%s): query=%r title=%r cat=%s",
                    reason or "not_exact",
                    query_name[:_ps_mod._MATCH_INPUT_CAP] if whole_on else query_name,
                    title, category)
    if diff_on and whole_name != today_name:
        _x1_text_diff_line(backstop_identity_verdict, ok, reason, whole_on, today_name, whole_name,
                           title, category, site, cache_key)
    return ok


def _display_product_names(product_data) -> List[str]:
    """M18 PO-verdict-text-05 / PO-recorded-13 — the ONE constructor for the
    user-facing product_names list (winner name, declarations, scores summary,
    tradeoffs, history/share denormalization). Routes through the shared
    dedup helper so a brand-prefixed `name` (vision products, or a parser that
    emits 'HealthAid HealthAid Vitamin D3') never doubles the brand."""
    from app.services.text_sanitize import dedup_brand_name
    return [
        dedup_brand_name(p.get("brand", ""), p.get("name", ""))
        for p in product_data
    ]


def _shopping_cache_key(brand: str, name: str, variant) -> str:
    """W4-7 Part C.1 -- THE `_get_price` shopping-cache / full_name key (M10 UNIT
    A3: the size-discriminator carrier). `_get_price` builds its key here; the
    fact-check readers use it under ENABLE_FACTCHECK_SHOPPING_KEY. Pinned by
    tests/test_multiplicity_discriminator_policy.py block B."""
    if variant and variant.lower() in name.lower():
        return f"{brand} {name}".strip()
    return f"{brand} {name} {variant or ''}".strip()


def _shopping_cache_key_or(brand, name, variant, fallback: str) -> str:
    """W4-7 (flagged call sites only) -- `_shopping_cache_key`, or `fallback`
    when the identity is malformed (a non-str variant / a None name raise inside
    the key expression). `_get_price` keeps calling the raw helper (its own
    gather contains the raise); `_fetch_product_data` must never newly raise."""
    try:
        return _shopping_cache_key(brand, name, variant)
    except Exception:  # noqa: BLE001 — a flagged read must degrade, never raise
        return fallback


# INC-P2 PRICE-NOT-LOST (P2-11 / P2R-4 / P2R-10): the two UNFLAGGED, log-only price
# cache lines. Each is built and emitted inside its own guard, so a logging fault
# can never lose a cached price or fail a cache write; names and numbers only.
def _p2_cache_hit_line(layer: str, age_raw: Any, brand: Any, name: Any) -> None:
    try:
        age = "unknown" if age_raw is None else str(int(age_raw))
        logger.info("PRICE_CACHE_HIT layer=%s age_s=%s product=%s %s", layer, age, brand, name)
    except Exception:  # noqa: BLE001
        pass


def _p2_cache_skip_line(full_name: Any, price_obj: Any, category: Any, site: str) -> None:
    """After should_cache_price returned False (the gate itself is unchanged): the
    first failing check's name, from price_service.price_cache_refusal_reason."""
    try:
        reason = _ps_mod.price_cache_refusal_reason(full_name, price_obj, category) or "unknown"
        _ps_mod.price_trace_note("cache_write", (full_name, "skip_" + reason))
        logger.info("PRICE_CACHE_SKIP reason=%s site=%s product=%s", reason, site, full_name)
    except Exception:  # noqa: BLE001
        pass


def _p2_stamp_seen_from_age(db_price: Dict[str, Any], age_raw: Any) -> None:
    """INC-P2 P2R-6 (caller holds the flag): an L2 row promoted to L1 carries
    `_seen_at` = now - its own age when the age is known (the L2 row has no seen
    time of its own; stated limit) and no `_seen_at` is there yet."""
    try:
        if age_raw is not None and _ps_mod.P2_SEEN_AT_KEY not in db_price:
            db_price[_ps_mod.P2_SEEN_AT_KEY] = _ps_mod.p2_seen_ago(int(age_raw))
    except Exception:  # noqa: BLE001
        pass


# W4-7 Part B -- the listing count REPLAYS the extractor once per row; every log
# record that replay emits (``[PRICE] Selected``, ``[PRICE_FILTER_TRACE]``, the
# W4-1 ``[SHOPPING_CURRENCY_TRUTH]`` and W4-2 ``[SHOPPING_DISCOVERY_URL]`` canary
# lines, the L2 content-safety line) would be a false or duplicate line in
# another flag's canary. A ContextVar-scoped filter drops exactly the records
# created inside the replay: other tasks/threads never see the var set.
_LISTING_COUNT_REPLAY: "contextvars.ContextVar[bool]" = contextvars.ContextVar(
    "_w47_listing_count_replay", default=False,
)
_LISTING_COUNT_REPLAY_LOGGERS = (
    "app.services.price_service",
    "app.services.content_safety_service",
    "app.services.exchange_rate_service",
    "app.services.source_router",
    "app.services.extraction_service",
)


class _ListingCountReplayLogFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return not _LISTING_COUNT_REPLAY.get()


_LISTING_COUNT_REPLAY_FILTER = _ListingCountReplayLogFilter()


def _count_identity_matched_rows(key: str, rows, region: str, category) -> int:
    """W4-7 Part B (ruling R4/R13) -- the honest listing count: the shopping rows
    the real `extract_price_from_shopping` accepts for this product (identity/
    title matched, priced), each row judged alone (the pool-level tier filter is
    NOT replayed -- stated limit). The replay logs NOTHING (the canary lines stay
    one per real extraction). Never raises."""
    if not rows:
        return 0
    currency = GCC_REGIONS.get(region, GCC_REGIONS["bahrain"])["currency"]
    for _name in _LISTING_COUNT_REPLAY_LOGGERS:
        logging.getLogger(_name).addFilter(_LISTING_COUNT_REPLAY_FILTER)  # idempotent
    n = 0
    _token = _LISTING_COUNT_REPLAY.set(True)
    try:
        for row in rows:
            try:
                if extract_price_from_shopping(key, [row], currency, category=category):
                    n += 1
            except Exception:  # noqa: BLE001 — a count must never break the fetch
                continue
    finally:
        _LISTING_COUNT_REPLAY.reset(_token)
    return n


def _mark_shopping_pool_captured(service, key: str, captured: bool) -> None:
    """W4-7 Part B (rulings R28 / R31a) -- flag-ON bookkeeping only. A shopping
    pool is CAPTURED iff the shopping list returned this request is NON-EMPTY.
    Every empty pool (a real empty search, a failed or timed-out search, no key
    or budget, the Tier-1 clamp-timeout substitution) and the supplements
    branch's synthetic `[]` (no call made; the key stays uncaptured when a later
    supplements stage overwrites it with a synthetic iHerb rating row) are NOT
    captured: their keys are kept in a per-service set the stash reads, so their
    count is None (unknown), never 0. The `_shopping_items_cache` writes
    themselves are untouched (other readers iterate that list); the last write
    for a key wins."""
    uncaptured = service.__dict__.setdefault("_shopping_uncaptured_keys", set())
    if captured:
        uncaptured.discard(key)
    else:
        uncaptured.add(key)


def _product_display_identity(
    brand: str, name: str, variant, search_query: str, is_vision: bool
):
    """(full_name, display_name) for a product's response payload + verdict
    prompt (M18 PO-verdict-text-05). Vision products previously got
    full_name = display_name = search_query, which is '{brand} {name}' with a
    camera `name` that routinely already starts with the brand — the
    deterministic 'TOM FORD TOM FORD ...' constructor. Both paths now build
    through dedup_brand_name; the text path keeps display_name = raw `name`
    (unchanged shape) and only dedups full_name. `search_query` itself is NOT
    touched (search/cache semantics preserved)."""
    from app.services.text_sanitize import dedup_brand_name
    if is_vision:
        full = dedup_brand_name(brand, name) or search_query
        return full, full
    full = dedup_brand_name(brand, f"{name} {variant or ''}".strip())
    return full, name


def _typed_image_text(product_info, full_name) -> str:
    """INC-I2b (I-8): the text the user typed for this product, for the words guard's
    typed concentration: the INC-R1 carrier ``_typed_name`` (a rewritten explicit dict),
    "" for a rewritten explicit dict without it (fail-open, never a resolver default),
    else ``full_name``."""
    info = product_info if isinstance(product_info, dict) else {}
    typed = info.get("_typed_name")
    if isinstance(typed, str):
        return typed
    brand = info.get("brand")
    if info.get("_explicit") and isinstance(brand, str) and brand.strip():
        return ""
    return full_name if isinstance(full_name, str) else ""


def _vision_identity_fields(vp) -> dict:
    """B3 (ENABLE_VISION_IDENTITY_V2): the identity evidence a V2-shaped
    vision product carries into the orchestrator's identity dict, for B2.

    Presence-gated on the V2 marker `_is_product` (no flag read here, so a
    mid-request flip cannot split one request): a V1 product (the five public
    keys only) -- and anything that is not a dict -- returns {} and the
    identity dict stays the base six keys byte for byte. These keys never
    reach `product_data` or the wire (`_fetch_product_data` builds a fresh
    result dict)."""
    if not isinstance(vp, dict) or "_is_product" not in vp:
        return {}
    features = vp.get("_distinguishing_features")
    return {
        "_vision_confidence": vp.get("confidence"),
        "_vision_category": vp.get("_category"),
        "_vision_distinguishing_features": (
            list(features) if isinstance(features, (list, tuple)) else []
        ),
        "_vision_is_product": bool(vp.get("_is_product")),
        "_vision_image_index": vp.get("_image_index"),
    }


async def _timed_task(label: str, coro, timings_dict):
    """Await a coroutine and record its elapsed time into timings_dict[label + '_ms'].
    Safe inside asyncio.gather — each wrapper records its OWN per-task wall (independent
    measurement) while gather still runs them concurrently. timings_dict=None → no-op."""
    if timings_dict is None:
        return await coro
    import time as _t
    t = _t.perf_counter()
    try:
        return await coro
    finally:
        timings_dict[f"{label}_ms"] = round((_t.perf_counter() - t) * 1000, 1)


async def _late_image_job(coro, bound: float, slot: Any, state: Dict[str, Any]) -> Optional[str]:
    """INC-I2a (ENABLE_IMAGE_LATE_BIND): ONE background picture job, bounded by
    IMAGE_LATE_MAX_SECONDS; its own timeout or a raise -> None. Logs ONE
    ``IMG_LATE job`` line; a cancel is logged and re-raised."""
    t0 = time.perf_counter()
    outcome = "none"
    url = None
    try:
        try:
            url = await asyncio.wait_for(coro, bound)
        except asyncio.TimeoutError:
            outcome, url = "timeout", None
        else:
            outcome = "accepted" if url else "none"
    except asyncio.CancelledError:
        outcome = "cancelled"
        raise
    except Exception:  # noqa: BLE001 - a broken job is a missing picture
        outcome, url = "error", None
    finally:
        logger.info("IMG_LATE job product=%s outcome=%s ms=%d stored=%d", slot, outcome,
                    int((time.perf_counter() - t0) * 1000),
                    1 if (isinstance(state, dict) and state.get("stored")) else 0)
    return url


def _late_page_image_choice(price: Any, is_vision: Any) -> Optional[str]:
    """INC-I2a: a pure mirror of the inline page-image override of
    _fetch_product_data on a price dict (the guard's https rule for text products,
    then D08 / D03 / the base http(s) test, in that order). None = no override."""
    if not price or not isinstance(price, dict):
        return None
    page_img = price.get("image_url")
    if _image_relevance.guard_enabled() and not is_vision and not (
        isinstance(page_img, str) and page_img.strip().startswith("https://")
    ):
        page_img = None
    if jsonld_widen.image_pipeline_v2_enabled():
        return jsonld_widen.allowed_image_url(page_img, price.get("url"), OFFICIAL_BRAND_DOMAINS) or None
    if data_guards_v2_enabled():
        return page_img.strip() if image_service._is_valid_image_url(page_img) else None
    if page_img and isinstance(page_img, str) and (
        page_img.startswith("http://") or page_img.startswith("https://")
    ):
        return page_img.strip()
    return None


def _late_bind_wait_seconds(deadline: Optional[float], now: float) -> float:
    """INC-I2a (R-5): the bind's wait from the run's own deadline:
    max(0, min(deadline - now - reserve, max_wait)); no deadline -> 0."""
    if deadline is None:
        return 0.0
    return max(0.0, min(deadline - now - image_service.image_late_bind_reserve_seconds(),
                        image_service.image_late_bind_max_wait_seconds()))


# Import from new modules
from app.services.price_service import (
    _convert_to_bhd,
    _convert_gpt_price_currency,
    validate_price_query,
    validate_scrape_url,
    is_product_url,
    is_counterfeit_listing,
    is_accessory,
    is_high_value_query,
    is_implausible_high_value_price,
    is_implausible_low_fragrance_price,
    is_price_showable,
    exact_gate_enabled,
    select_best,
    should_cache_price,
    public_price_view,
    make_pending_price,
    _infer_category_from_query,
    set_resolved_price_category,
    shopping_listing_matches,
    shopping_strict_currency_enabled,
    shopping_strict_currency_pend,
    shopping_bare_number_refusal_enabled,
    shopping_bare_number_refused,
    shopping_currency_truth_enabled,
    _shopping_display_currency,
    _shopping_unconvertible_foreign_iso,
    _shopping_bh_host_evidence,
    _shopping_price_residue,
    shopping_discovery_url_split_enabled,
    _shopping_split_discovery_url,
    _drop_denied_shopping_rows,  # D03 F1-1 - the stash drops denied Shopping rows
    reconcile_pair_sizes,
    reconcile_pair_fairness,
    apply_region_currency_guard,
    apply_prescoring_showable_guard,
    is_price_plausible,
    is_luxury_brand,
    is_supplement_query,
    extract_domain,
    parse_price_string,
    detect_currency,
    extract_sizes_ml,
    normalize_words,
    numbers_match,
    strict_title_match,
    variant_mismatch,
    get_retailer_score,
    has_retailer_url,
    build_retailer_url,
    sanitize_gpt_price,
    get_official_domain,
    extract_price_from_shopping,
    extract_jsonld_price,
    extract_price_from_html,
    curl_fetch_html,
    fetch_page_price,
    fetch_shopify_price,
    bind_shopify_named_read_scope,
    fetch_bolo_price,
    fetch_boutiqaat_price,
    fetch_nasser_price,
    fetch_iherb_price,
    fetch_pharmacy_price,
    fan_out_price_lookup,
    # Constants re-exported for backward compat
    MODEL_VARIANT_PATTERN,
    PRICE_CACHE_TTL,
    # Faithful-Results Phase 1 — source_method-keyed cache TTL policy.
    GENUINE_PRICE_CACHE_TTL,
    NEGATIVE_PRICE_CACHE_TTL,
    price_cache_ttl,
    # Issue #53 — the SAME genuine/non-genuine predicate price_cache_ttl branches
    # on, reused (never re-derived) to decide whether a persist disproves a
    # `nogenuine:` sentinel.
    is_genuine_price,
    # Issue #54 — default-OFF guard that stops a slow Tier-3 GPT estimate from
    # clobbering a genuine price that landed at L1 while it was in flight.
    genuine_clobber_guard_enabled,
    # Issue #57 — default-OFF: promote an L2 row into L1 with its REMAINING
    # freshness (price_cache_ttl minus the row's age) instead of a full TTL.
    l2_promotion_remaining_ttl_enabled,
    # Task 1.4 — size-aware price cache key (no storage/size variant collision).
    build_size_aware_price_cache_key,
    size_variant_token,
    # Task 1.3 — negative-cache for structural genuine-BH dead-ends.
    negative_cache_key,
    should_negative_cache,
    # Task 1.6 — genuine-method set for the cache-observability classification.
    _GENUINE_BH_SOURCE_METHODS,
    RETAILER_TIERS,
    DEFAULT_RETAILER_SCORE,
    RETAILER_SEARCH_URLS,
    ACCESSORY_KEYWORDS,
    HIGH_VALUE_KEYWORDS,
    COUNTERFEIT_KEYWORDS,
    LUXURY_BRAND_KEYWORDS,
    OFFICIAL_BRAND_DOMAINS,
    AUTHORIZED_LUXURY_RETAILERS,
    GCC_LUXURY_RETAILERS,
    SUPPLEMENT_KEYWORDS,
    MANUFACTURER_BRAND_WORDS,
    PHARMACY_DOMAINS,
    CURRENCY_SYMBOLS,
    CURRENCY_CODES,
    PAGE_SCRAPE_TIMEOUT,
    TIER_15_BUDGET_TIMEOUT,
    ENABLE_PAGE_SCRAPE,
)
# INC-P2 PRICE-NOT-LOST (ENABLE_PRICE_NOT_LOST): read through the module attribute, so
# the flag and the trace helpers are looked up per call (and patchable in tests).
from app.services import price_service as _ps_mod
from app.services.rating_service import (
    get_rating_tier,
    collect_retailer_ratings,
    extract_rating_from_shopping,
    get_verified_rating,
    RATING_TIER_1,
    RATING_TIER_2,
    RATING_TIER_3,
)
# L2.5 — confidence-driven escalation replaces the legacy is_luxury_brand()
# gate. The predicate fires the Tier 1.5 page-scrape cascade for ANY category
# (electronics, supplements, fragrances, ...) when Tier 1 Serper data is
# low-confidence — not just for luxury brands.
from app.services.confidence_service import (
    compute_price_confidence,
    should_escalate,
)
from app.services.review_service import (
    clean_review_content,
    clean_review_citations,
    build_retailer_quotes_from_reviews,
    format_review_search_results,
    get_reviews as _get_reviews_standalone,
    REVIEWS_CACHE_TTL,
    CATEGORY_REVIEW_TERMS,
    GARBAGE_PATTERNS,
    NEGATIVE_INDICATORS,
    POSITIVE_INDICATORS,
    UNIFIED_TIMEOUT_MARK,  # FANOUT-STARVE FY19
    unified_search_timed_out,  # FANOUT-STARVE FY19
)
from app.services.fact_check_service import (
    verify_spec_citations,
    cross_validate_specs_with_shopping,
    verify_review_sentiment,
    verify_price,
    build_fact_check,
    is_data_freshness_shaky,
    NUMERIC_SPEC_FIELDS,
)
from app.services.response_builder import (
    build_comparison_response,
    derive_rating_from_scores,
    _youtube_signal_for_response,  # S3 L2 — streaming reviews-event parity
    # M20 #99/#110 — the shared winner chokepoint + the deterministic verdict
    # template. Both live in response_builder because THIS module imports it at
    # module level (the reverse import is lazy, so the other direction cycles).
    deterministic_verdict_fields,
    reconcile_winner_prose,
    _honest_partial_scoring_enabled,  # W4-4 — per-call flag reader
    scrub_verdict_prose,  # W4-12 — the pre-verdict score-internals scrub
    single_verdict_margin_enabled,  # W4-12 — per-call flag reader
    _calibrated_gap,  # W4-12 — the pre-nudge calibrated gap
)
from app.services.image_service import get_product_image_url
# D03 (ENABLE_DATA_GUARDS_V2): the Tier 1.5 piggyback below goes through the
# image validator (which carries the banned-host deny) under the flag only,
# reached through the module attribute so a patch of
# image_service._is_valid_image_url takes effect here (fix-round ruling F1-6).
from app.services import image_service
# INC-I1 (ENABLE_IMAGE_RELEVANCE_GUARD, read per call): the picture-must-match
# identity of the image task and the https rule of the page-image override, by
# MODULE ATTRIBUTE (a patch of the leaf takes effect here).
from app.services import image_relevance as _image_relevance
from app.services.deny_hosts import data_guards_v2_enabled, is_denied_url
# D08 (ENABLE_IMAGE_PIPELINE_V2 / ENABLE_JSONLD_RATING): the stdlib leaf, by
# MODULE ATTRIBUTE so the per-call flag readers, the robots seam and the clock
# seam are read at call time (a patch of the leaf takes effect here).
from app.services import jsonld_widen
# D14 (ENABLE_LIVE_ROBOTS_REGISTRY): the per-compare attempt aggregator (bind +
# flush) and S81-17 (ENABLE_KB_INGEST / ENABLE_FIELD_STATUS_METADATA): the ingest
# tail; both by MODULE ATTRIBUTE, every flag read per call.
from app.services import live_robots
from app.services import kb_ingest
# S81-18 (ENABLE_KB_FIRST_SERVE / ENABLE_VERDICT_CACHE_LOG): the KB-first serve and
# the verdict-cache key log, by MODULE ATTRIBUTE (every flag read per call).
from app.services import kb_serve
from app.services import stored_price_fallback as _sv0
# B.0 (Bundle B Lane F1) — Bahrain-first source registry. Wires the weighted
# SOURCE_REGISTRY into the Tier 1.5 price-escalation cascade: a Bahrain
# `site:` discovery query runs FIRST, and every candidate is gated registry-
# first (score_source >= 1.5) with the legacy whitelist sets as fallback.
from app.services.source_router import (
    build_site_discovery_query,
    score_source,
    source_usage,
    is_wrong_locale_url,
    is_non_pdp_listing_url,
    rewrite_to_bh_locale,
    is_render_only_domain,
    get_sources_for_category,
    get_shopify_sources_for_category,
    get_algolia_sources_for_category,
    get_sitemap_sources_for_category,
    get_jsonapi_sources_for_category,
    get_curl_pagescrape_sources_for_category,
    # Launch coverage fix (2026-07-06) — orphaned Shopify-shaped catalog rows
    # (local GCC perfume houses) routed through fetch_shopify_price.
    get_gcc_shopify_pagescrape_sources_for_category,
    # BH/GCC source-build (2026-06-25) — the 6 new $0 direct-fetch selectors.
    get_woo_sources_for_category,
    get_salla_sources_for_category,
    get_occ_sources_for_category,
    get_magento_gql_sources_for_category,
    get_unbxd_sources_for_category,
    get_restjson_sources_for_category,
    # Wave C C3 — the noon-BH direct catalog+PDP adapter selector.
    get_noon_sources_for_category,
    registry_tier,
)
# BH/GCC source-build (2026-06-25) — the 6 new genuine/converted price adapters
# (each: async fetch_*_price(domain, product_name, currency="BHD") → price dict |
# None; strict no-fab + is_price_showable + L2 content-safety; never raises). They
# live in their own modules (NOT price_service) and import FROM price_service, so
# there is no import cycle with this orchestrator.
from app.services.woocommerce_service import fetch_woocommerce_store_api_price
from app.services.salla_service import fetch_salla_api_price
from app.services.occ_service import fetch_occ_rest_price
from app.services.magento_graphql_service import fetch_magento_graphql_price
from app.services.unbxd_service import fetch_unbxd_price
from app.services.rest_json_service import fetch_rest_json_price
# Wave C C3 — noon-BH: x-locale en-bh search door + /bahrain-en PDP JSON-LD
# confirm (buy-box offers[0], never min). Genuine page_scrape_jsonld BHD.
from app.services.noon_service import fetch_noon_price
from app.services.sitemap_discovery_service import (
    sitemap_discovery_is_cold,
    sitemap_domains_now_built,
    sitemap_unbuilt_domains,
)


# Direct-adapter mechanisms that SHORT-CIRCUIT the price cascade BEFORE the Serper
# `site:` discovery wave. A bahrain-tier source with one of these mechanisms (or the
# is_shopify/is_algolia flags) is reached by a $0 direct fetch, not by discovery — so
# its existence does NOT mean discovery will be wasted, but it also doesn't NEED the
# discovery prefetch. A bahrain-tier price source with NONE of these is a plain
# page-scrape source (e.g. gcc.luluhypermarket.com, talabat.com) reachable ONLY via
# the Serper `site:` discovery cascade.
_DIRECT_ADAPTER_MECHANISMS = frozenset({
    "shopify", "algolia", "sitemap", "curl", "json_api",
    "woo_store_json", "salla_api", "occ_rest", "magento_graphql",
    "unbxd", "rest_json",
    # Wave C C3 — noon-BH direct adapter (never a discovery-only source).
    "noon_catalog",
})


def _bahrain_discovery_only_sources(category: str) -> list:
    """Genuine-BH starvation fix (2026-06-27) — bahrain-tier PRICE sources for
    `category` that are reachable ONLY via the Serper `site:` discovery cascade
    (plain page-scrape, e.g. gcc.luluhypermarket.com / talabat.com), i.e. NOT a
    Shopify/Algolia/sitemap/jsonapi/woo/salla/occ/magento/unbxd/rest_json direct
    adapter. These never short-circuit before discovery, so when one exists the
    discovery prefetch is genuinely USED (never wasted) and must fire concurrently
    with serper_shopping rather than be suppressed by an unrelated direct adapter's
    presence. Returns a (possibly empty) list — never raises."""
    try:
        sources = get_sources_for_category(category, usage="price")
    except Exception:  # noqa: BLE001 — registry read must never break the price race
        return []
    out = []
    for s in sources:
        if getattr(s, "tier", "") != "bahrain":
            continue
        if getattr(s, "is_shopify", False) or getattr(s, "is_algolia", False):
            continue
        if (getattr(s, "mechanism", "") or "") in _DIRECT_ADAPTER_MECHANISMS:
            continue
        out.append(s)
    return out


# INC-SLOW1 (ENABLE_EARLY_SITE_DISCOVERY, default OFF, read per call): the categories in
# which a category with an Algolia store may still start a local site search with the
# shopping stage. One category by ruling; a wider set is a later unit.
_EARLY_SITE_DISCOVERY_CATEGORIES = frozenset({"fragrances"})


def _early_site_discovery(category: str, is_supplement: bool, has_algolia: bool,
                          has_discovery_only: bool) -> bool:
    """INC-SLOW1: True when the switch starts a local site search early for a category
    whose Algolia store suppressed it. The switch is read LAST, only when every
    other condition holds; never at import."""
    return (
        category in _EARLY_SITE_DISCOVERY_CATEGORIES
        and not is_supplement
        and has_algolia
        and has_discovery_only
        and ENABLE_PAGE_SCRAPE
        and _flag_on("ENABLE_EARLY_SITE_DISCOVERY")
    )


def _early_bahrain_site_query(full_name: str, category: str,
                              limit: int = 8) -> Tuple[str, int, int]:
    """INC-SLOW1: the Bahraini query of a local site search with the shops reachable
    ONLY through it first (registry order), then the other Bahraini price rows; at
    most `limit` hosts. Returns (query, hosts, discovery_only); ("", 0, 0) on an
    empty or failed read, so the caller keeps its own query. Never raises."""
    try:
        only = [s.domain for s in _bahrain_discovery_only_sources(category)]
        rest = [
            s.domain for s in get_sources_for_category(category, usage="price")
            if getattr(s, "tier", "") == "bahrain" and s.domain not in only
        ]
    except Exception:  # noqa: BLE001 - a registry read never breaks the price race
        return "", 0, 0
    domains = (only + rest)[:limit]
    if not domains:
        return "", 0, 0
    query = f"{full_name} " + " OR ".join(f"site:{d}" for d in domains)
    return query, len(domains), sum(1 for d in domains if d in only)


SERPER_API_KEY = os.getenv("SERPER_API_KEY")

logger = logging.getLogger(__name__)

# Cache TTLs
SPECS_CACHE_TTL = 7 * 24 * 60 * 60    # 7 days

# Bundle E § Decision 8 + Decision 9 — hard cap on the streaming pipeline.
# A runaway scraper or slow GPT response cannot extend the SSE stream past
# this many seconds. M13-04 CORRECTION: today the `asyncio.wait_for(...)` in
# compare_from_text_streaming wraps ONLY Phase 1 (the two _fetch_product_data
# calls) — NOT scoring or the verdict. The post-Phase-1 tail (generate_comparison
# + self-critique + output moderation) has always run UNBOUNDED past this cap, so
# a slow GPT verdict could keep the connection alive ~150s until the client's 120s
# axios timeout with no error event. ENABLE_FULL_STREAM_DEADLINE (default OFF)
# extends this cap over that tail: a deadline computed at generator entry, with the
# RESIDUAL budget wrapping each tail await; on expiry it yields the best-available
# PARTIAL. Flag OFF -> the tail is unbounded, exactly as before.
STREAM_HARD_CAP_SECONDS = float(os.getenv("STREAM_HARD_CAP_SECONDS", "25.0"))


def _full_stream_deadline_enabled() -> bool:
    """ENABLE_FULL_STREAM_DEADLINE (default OFF) — read PER CALL. Extends the
    STREAM_HARD_CAP_SECONDS cap over the post-Phase-1 verdict/critique/moderation
    tail. Default OFF because it changes the timeout envelope of a currently-
    unbounded tail: a slow-but-valid verdict that completes at 60s today would be
    cut to a PARTIAL. Canary before flipping."""
    return os.getenv("ENABLE_FULL_STREAM_DEADLINE", "").strip().lower() in (
        "true", "1", "yes", "on",
    )


def _price_parse_offload_enabled() -> bool:
    """ENABLE_PRICE_PARSE_OFFLOAD (W0-4, default OFF) — read PER CALL, so a
    Railway flip needs no restart. Mirrors
    `price_service.price_parse_offload_enabled`; kept as a local one-liner so
    this module owns its own env read rather than importing a predicate."""
    return os.getenv("ENABLE_PRICE_PARSE_OFFLOAD", "false").strip().lower() in (
        "true", "1", "yes", "on",
    )


async def _extract_price_from_html_maybe_offloaded(
    html: str, full_name: str, currency: str, retailer_domain: str, url: str,
    stock_out: Optional[List[Any]] = None,
) -> Optional[Dict[str, Any]]:
    """W0-4 / LS-CONCURRENCY-LIMITS-01 — the render legs' price parse.

    `extract_price_from_html` is pure-sync and CPU-bound (no await, no Redis, no
    HTTP anywhere in its call graph), and both render scrapers are `async def`
    on a single uvicorn worker, so calling it inline held the event loop for the
    whole parse and stalled every other in-flight request. Under the flag it
    runs on a worker thread instead.

    The module-global name is resolved at CALL time — never aliased at import —
    so a monkeypatched `structured_comparison_service.extract_price_from_html`
    is still what runs, on either branch. Flag OFF: the same inline call the two
    render legs made before, awaited on a coroutine that never suspends, so the
    parse still runs on the caller's thread and nothing else can interleave."""
    if _price_parse_offload_enabled():
        # R-W04 — under the flag the parse input is capped at
        # price_service.PRICE_FETCH_MAX_BYTES (W0-4b; the callers' html_kb
        # telemetry is computed from the raw body before this) and the parse runs
        # on the bounded price-parse pool (W0-4d). Resolved at call time.
        from app.services import price_service as _w04_ps
        if html:
            html = html[:_w04_ps.PRICE_FETCH_MAX_BYTES]
        return await _w04_ps.run_parse_offloaded(
            extract_price_from_html, html, full_name, currency, retailer_domain, url,
            **({"stock_out": stock_out} if stock_out is not None else {}),
        )
    return extract_price_from_html(
        html, full_name, currency, retailer_domain, url,
        **({"stock_out": stock_out} if stock_out is not None else {}))

# I5.7 — the OUTER per-product price-race cap (wraps the whole _get_price path:
# Tier 1 + escalation + the inner fan_out + Tier 3 estimate). Module-level so it's
# explicit + test-patchable (Fix A's timeout→parked test shrinks it). On timeout
# the Phase-1 handler now falls back to self._parked_price (never None).
_PRICE_RACE_TIMEOUT = float(os.getenv("PRICE_RACE_TIMEOUT", "15.0"))

# WS1 (genuine-bh-latency bundle, D2) — friendly, no-scary-copy message for a
# TRUE hard-cap timeout (the 503/TIMEOUT path, only when NO usable data landed).
# Obeys the copy contract in SmartCompareApp/src/i18n/.copy-policy.json: NO
# "couldn't" / "try again" / "Failed to". The FE i18n-substitutes by CODE
# ("TIMEOUT"), so this string is the API-level fallback, not the rendered copy.
TIMEOUT_FRIENDLY_MESSAGE = "Still gathering prices — give it another tap in a moment."

# W1-3 — copy for the LLM-preflight short-circuit. Same friendly register as
# TIMEOUT_FRIENDLY_MESSAGE and inside the Build-Principle-#4 copy contract (no
# "couldn't", no "try again", no "Failed to").
LLM_UNAVAILABLE_FRIENDLY_MESSAGE = (
    "Still warming up the comparison engine — give it another tap in a moment."
)

# W4-9 (PO-RECORDED-MEASURED-05) — the generic catch's user-facing copy. str(e)
# on this path carries Supabase hostnames, table names, Postgres SQLSTATE codes
# and upstream URLs; the raw text stays in the logger.error(..., exc_info=True)
# at each catch and in Sentry, never in a response. Same register as
# TIMEOUT_FRIENDLY_MESSAGE and inside the Build-Principle-#4 copy contract (no
# "couldn't", no "try again", no "Failed to"). The FE i18n-substitutes by CODE
# ("INTERNAL_ERROR"), so this string is the API-level fallback only.
INTERNAL_ERROR_FRIENDLY_MESSAGE = (
    "Something went wrong on our side — give it another tap in a moment."
)

# W4-9 — the ONLY other codeless failure copy the orchestrators produce (the
# sync and stream parser exits). Named so text_routes' floors can tell a
# legitimate codeless sentence from a leaked exception without a heuristic.
PRODUCT_PARSE_FAILURE_MESSAGE = (
    "Could not identify two products to compare. Try: 'iPhone 15 vs Galaxy S24'"
)


def _llm_preflight_short_circuits() -> bool:
    """W1-3 — True when the compare must NOT start because the `openai` breaker
    is OPEN and still inside its cooldown.

    Deliberately calls the READ-ONLY preflight, never `is_circuit_closed`: the
    latter increments the half-open probe counter (CB_HALF_OPEN_MAX_CALLS == 1),
    so using it here would spend the single recovery probe on a compare that may
    never reach an LLM dispatch at all — and, since nothing would then record an
    outcome, the breaker would stay half-open with its budget spent and deny
    every later compare indefinitely. A half-open (or cooldown-expired) breaker
    PROCEEDS from here, so the probe is spent at a real dispatch inside
    api_budget_service.guarded_llm_create, which records success or failure.
    Flag OFF short-circuits the check itself, so nothing is read at all."""
    # S81-06 (R-S06-4 / GC-1): every role flag OFF -> exactly the openai preflight;
    # else the AND of the preflights of every provider an ON role decides.
    return llm_preflight_breaker_enabled() and not _llm_router.active_provider_preflight_allows()


def _fan_out_budget_seconds() -> float:
    """WS3/D5 — the shared Tier-1.5 two-wave (curl + render) budget, in seconds.
    Read LIVE from FAN_OUT_BUDGET_SECONDS so the off-clock warmer process can
    raise it to 35s (letting Firecrawl/Scrape.do finish luxury SPAs) WITHOUT a
    restart, while live traffic keeps the sacred 12s default. Malformed values
    fall back to 12.0. Read per-call (not cached) so an env flip / monkeypatch
    takes effect immediately; the cost is one getenv per price escalation,
    which is negligible next to the scrape it gates."""
    try:
        return float(os.getenv("FAN_OUT_BUDGET_SECONDS", "12.0"))
    except (TypeError, ValueError):
        return 12.0


# ---------------------------------------------------------------------------
# FANOUT-STARVE (session 75, 2026-10-09) -- the three flags and their knobs.
# Every reader runs PER CALL (the price_service.exact_gate_enabled idiom), never
# at import, so a Railway flip needs no restart; every knob rejects unset / "" /
# garbage / non-finite / <= 0 and falls back to its default.
# ---------------------------------------------------------------------------
def _flag_on(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in ("true", "1", "yes", "on")


def _phase1_race_outcome(res: Any) -> str:
    """S78-F8 (D3): classify one Phase-1 gather result the way the post-gather loop
    does: an asyncio.TimeoutError instance (the per-race wait_for cap OR a
    TimeoutError raised inside the race -- one class since 3.11) -> "timeout"; any
    other BaseException instance (CancelledError included, which the loop stores as
    a value) -> "error"; anything else (None included) -> "ok". Pure."""
    if isinstance(res, asyncio.TimeoutError):
        return "timeout"
    if isinstance(res, BaseException):
        return "error"
    return "ok"


def _float_knob(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(value) or value <= 0:
        return default
    return value


def _parse_timeout_seconds() -> float:
    """FS-R3 (ii): the stall-guard bound on parse_product_query (default 8.0 s)."""
    return _float_knob("PARSE_TIMEOUT_SECONDS", 8.0)


def _unified_search_timeout_seconds() -> float:
    """D5 / FS-R8: the bound on the unified search (default 12.0 s)."""
    return _float_knob("UNIFIED_SEARCH_TIMEOUT_SECONDS", 12.0)


def _phase2_min_residual_seconds() -> float:
    """D7 / FS-R4: skip Phase 2 below this residual to the compare deadline (8.0 s)."""
    return _float_knob("PHASE2_MIN_RESIDUAL_SECONDS", 8.0)


def _phase2_cached_rating_enabled() -> bool:
    """INC-X8 PHASE2-CACHED-RATING (ENABLE_PHASE2_CACHED_RATING, default OFF,
    read per call)."""
    return _flag_on("ENABLE_PHASE2_CACHED_RATING")


def _phase2_cached_rating(full_name: str, cache: Any) -> Dict[str, Any]:
    """INC-X8: the free tier of rating_service.get_verified_rating and nothing
    else: `extract_rating_from_shopping` over the product's IN-MEMORY shopping
    rows, accepted only when it found a rating whose confidence is not "low"
    (the same acceptance rule as get_verified_rating's tier 0). Pure and
    synchronous: no network, no LLM, no await. Anything else -> the default
    empty rating dict (the base result of a skipped Phase 2)."""
    empty = {"rating": None, "review_count": None, "rating_verified": False, "rating_source": None}
    rows = cache.get(full_name, []) if isinstance(cache, dict) else []
    if not rows:
        return empty
    found = extract_rating_from_shopping(full_name, rows)
    if found and found.get("rating") and (found.get("rating_source") or {}).get("confidence") != "low":
        return found
    return empty


def _tail_reserve_seconds() -> float:
    """S78-TG (TG2): the post-Phase-1 tail the Tier-2/3 residual guard keeps free
    (default 6.5 s = the measured 6.1 s Phase-1 end -> moderation). Read per call;
    unset / blank / garbage / non-finite / <= 0 -> 6.5 (the S65d float-knob rule).
    One knob for this guard and plan fix 5 (ruling TG-A7 / Q3).
    S81-06 (R-S06-9): ANTHROPIC_TAIL_RESERVE_SECONDS only when the verdict role
    decides anthropic for this request; else the base read."""
    if _llm_router.decide("verdict") == "anthropic":
        return _llm_router.tail_reserve_seconds_for_request()
    return _float_knob("TAIL_RESERVE_SECONDS", 6.5)


def _text_check_cap(seconds: float) -> float:
    """S81-07m: the request cap `seconds`, with the text check's own seconds while it acts."""
    own = _llm_router.moderation_own_seconds()
    return seconds + own if own else seconds


def _frame_reviews(reviews: Dict[str, Any]) -> Dict[str, Any]:
    """S81-07m: the reviews the `reviews` frame summarises: none while the text check acts."""
    return {} if _llm_router.decide("moderation") == "anthropic" else reviews


def _tier_fill_residual_short(residual: float, wall_seconds: float) -> bool:
    """S78-TG (TG3): True when a fill whose outer wall is `wall_seconds` must be
    skipped -- the residual to the compare deadline is STRICTLY below wall + reserve."""
    return residual < wall_seconds + _tail_reserve_seconds()


_VS_SPLIT_RE = re.compile(r" vs ", re.IGNORECASE)


def _split_on_vs(query: str) -> Optional[Tuple[str, str]]:
    """FS-R3: the two halves of `query` around its FIRST case-insensitive " vs ",
    stripped, each non-empty before and after sanitize_prompt_input(max 80);
    None when the query does not split cleanly (the LLM parse runs as today).
    FY20: a half that still contains " vs " (a three-way string) is not clean either."""
    parts = _VS_SPLIT_RE.split(query or "", maxsplit=1)
    if len(parts) != 2:
        return None
    left, right = parts[0].strip(), parts[1].strip()
    if not left or not right:
        return None
    if _VS_SPLIT_RE.search(parts[0]) or _VS_SPLIT_RE.search(parts[1]):
        return None
    if not sanitize_prompt_input(left, max_length=80) or not sanitize_prompt_input(right, max_length=80):
        return None
    return left, right


def _explicit_pair_products(halves: Tuple[str, str]) -> List[Dict[str, Any]]:
    """The explicit-pair product shape of the Step-1 `explicit_pair` branch (brand "",
    sanitized name, deterministic category, `_explicit` True), shared by the FS-R3
    pre-split and the stall-guard fallback so the builders cannot drift."""
    products = []
    for raw in halves[:2]:
        safe = sanitize_prompt_input(raw, max_length=80)
        category = classify_category_from_text(safe)
        products.append({
            "brand": "", "name": safe, "variant": None,
            "category": category, "search_query": safe, "_explicit": True,
        })
    return products


def _parse_marks(parsed: Any) -> Dict[str, bool]:
    """FS-R3 m9: the additive metadata marks of a Step-1 result that skipped the LLM
    (`parse_presplit` / `parse_fallback`); {} for every result the LLM produced.
    FY3 (belt and braces; the seam already strips any `_parse_*` key the LLM's own
    JSON carried): a mark counts only while its own flag is on, read per call."""
    marks: Dict[str, bool] = {}
    if isinstance(parsed, dict):
        if parsed.get("_parse_presplit") is True and _flag_on("ENABLE_PARSE_PRESPLIT"):
            marks["parse_presplit"] = True
        if parsed.get("_parse_fallback") is True and _flag_on("ENABLE_PARSE_BUDGET"):
            marks["parse_fallback"] = True
    return marks


def _strip_parse_marks(parsed: Any) -> Any:
    """FY3: a dict the LLM parse returned never carries a `_parse_*` key past the seam,
    so only the pre-split / fallback builders can set a mark (a model reply carrying
    one -- a prompt injection or a hallucination -- moves no response byte). The same
    object is returned when there is nothing to strip (flag-OFF byte identity)."""
    if isinstance(parsed, dict) and any(
        isinstance(key, str) and key.startswith("_parse_") for key in parsed
    ):
        return {
            key: value for key, value in parsed.items()
            if not (isinstance(key, str) and key.startswith("_parse_"))
        }
    return parsed


def _genuine_priority_enabled() -> bool:
    """ENABLE_GENUINE_PRICE_PRIORITY (fix-ladder item 1, default OFF — ships
    DORMANT; do NOT flip anywhere without the live-tuning measurement pass).

    Deadline-aware upstream clamping + genuine-over-parked-converted preference
    in the price race: every upstream wait inside _get_price (Tier-1 shopping,
    shopify/algolia/adapter consumes, discovery gather, electronics backfill)
    is clamped so GENUINE_MIN_BUDGET_SECONDS remains for the genuine fan_out,
    select_best gets a stable lexicographic final tiebreak, and a race miss
    recovers a COMPLETED showable genuine candidate over the parked converted.
    Flag-OFF = byte-identical behavior at every touched site.

    Read FRESH per call (the _price_cache_bust_enabled pattern, NOT process-
    cached) so live-tuning / the warmer can flip without a redeploy.

    RISKS (recon_determinism §11 — MEASURE BEFORE flipping in Railway):
      (1) flag-ON pushes the average price wall toward the full 15s on cold
          queries (the race no longer ends early on parked converted) → watch
          metadata.partial + 503 TIMEOUT rates vs STREAM_HARD_CAP;
      (2) a clamped Tier-1 shopping call drops the parked converted AND empties
          self._shopping_items_cache (ratings Tier-1 degrades) — if genuine
          ALSO misses, coverage degrades past converted to Tier-2/3 (a
          deliberate priority trade; the clamp INFO log makes fire-rate
          measurable — if >~5% of compares, raise the cap or lower the reserve);
      (3) the 0.5s clamp floors mean 4+ sequential floors can still eat ~2-3s
          pathologically — the reserve is best-effort (violation INFO at the
          fan_out budget site);
      (4) stable_tiebreak can change the cross-run winner identity for TRUE
          ties (different retailer vs pre-fix runs) — expected: that IS the
          determinism;
      (5) the supplement branch is untouched (its stages have their own
          4/5/3s caps and no converted-park race)."""
    return os.getenv("ENABLE_GENUINE_PRICE_PRIORITY", "").strip().lower() in (
        "true", "1", "yes", "on",
    )


def _genuine_min_budget_seconds() -> float:
    """GENUINE_MIN_BUDGET_SECONDS (default 6.0) — the fan_out reserve the
    upstream clamps protect when ENABLE_GENUINE_PRICE_PRIORITY is on. 6.0 =
    half the 12s FAN_OUT_BUDGET_SECONDS: enough for the curl wave's early-exit
    (2-source-confirm / rank>=85) on BH PDPs; live-tuning adjusts. Same
    live-read try/except-float pattern as _fan_out_budget_seconds."""
    try:
        return float(os.getenv("GENUINE_MIN_BUDGET_SECONDS", "6.0"))
    except (TypeError, ValueError):
        return 6.0


def _pre_reserve_remaining(cap: float, race_deadline: Optional[float]) -> float:
    """Clamp an upstream wait inside _get_price so GENUINE_MIN_BUDGET_SECONDS
    remains for the genuine fan_out before the _PRICE_RACE_TIMEOUT deadline.

    Flag-OFF (`race_deadline is None`) returns `cap` UNCHANGED — byte-identical
    legacy timeouts at every call site. Flag-ON returns
    max(0.5, min(cap, remaining_to_deadline - reserve)): the 0.5s floor keeps a
    degenerate/tiny deadline from producing a zero/negative wait (with a
    sub-second monkeypatched cap the floor can EXCEED the remaining budget —
    acceptable: the caller's outer wait_for still cancels at the real cap).

    Module-level (an explicit race_deadline param, not a _get_price closure) so
    the flag-OFF cap passthrough is directly pinned by tests."""
    if race_deadline is None:
        return cap
    rem = (race_deadline - time.monotonic()) - _genuine_min_budget_seconds()
    return max(0.5, min(cap, rem))


# I5.6 lever-3 — per-race cap on the Phase-2 verified-rating fetch. The rating
# cascade (Serper Tier 1→2→3 + GPT fallback) was the one UNCAPPED Phase-2 race;
# 4s matches the measured warm rating floor with headroom while keeping a slow
# cold cascade from dragging the Phase-2 gather past budget. On timeout the rating
# falls back to the benign default + GPT-review-aggregate path (zero quality
# change vs the pre-cap behavior, which made the user wait on the same slow call).
_PHASE2_RATING_TIMEOUT = 4.0


def build_settle_update_event(
    *,
    field: str,
    new_value: Any,
    source_rank: int,
) -> Tuple[str, Dict[str, Any]]:
    """Compose a `settle_update` SSE event per design § Decision 8.

    Payload contract: `{field, new_value, source_rank}`. Frontend fades the
    new value into the corresponding spot in result state. Returned as the
    `(event_type, payload)` tuple our streaming generator yields.
    """
    return (
        "settle_update",
        {
            "field": field,
            "new_value": new_value,
            "source_rank": source_rank,
        },
    )


def build_confidence_upgrade_event(
    *,
    dimension_key: str,
    new_confidence: str,
) -> Tuple[str, Dict[str, Any]]:
    """Compose a `confidence_upgrade` SSE event per design § Decision 8.

    Payload contract: `{dimension_key, new_confidence}`. Frontend pops the
    confidence dot from gray to emerald when this fires for a dimension.
    """
    return (
        "confidence_upgrade",
        {
            "dimension_key": dimension_key,
            "new_confidence": new_confidence,
        },
    )


# Bundle E § Decision 8 — quality-ranker rank values for the luxury cascade.
# Mirrors PRICE_SOURCE_RANK in app/services/quality_ranker.py; centralised
# here so the scraper-builder can stamp each candidate at construction time
# without importing quality_ranker (which would create a circular dep risk
# in the future if quality_ranker grows to need price_service helpers).
_RANK_FIRECRAWL_BRAND_DOMAIN = 90
_RANK_PAGE_SCRAPE_JSONLD = 85
_RANK_SCRAPEDO_RENDERED = 70

# S3 coverage #3 (skin-002 timeout trim) — max distinct is_render_only domains
# the paid render wave will attempt. Each domain costs a Firecrawl+Scrape.do
# pair (slow; lower-weight SPAs 429/timeout). candidate_urls is pre-ordered by
# source_weight (bahrain->gcc), so the top-N keeps the genuine winner + drops
# the redundant slow tail. Tunable via env for the offline wall sweep.
_RENDER_WAVE_MAX_DOMAINS = int(os.getenv("RENDER_WAVE_MAX_DOMAINS", "2"))

# S3 #21/#1 — outer cap on the Tier-2 Algolia direct-query gather (config
# harvest + one index query per source). Kept tight so it never eats the budget
# before discovery/render; a timeout just falls through to discovery.
_ALGOLIA_TIER2_TIMEOUT = float(os.getenv("ALGOLIA_TIER2_TIMEOUT", "5.0"))


# ---------------------------------------------------------------------------
# #51 part (a) — CONVERTED PROVENANCE THROUGH THE FAN-OUT
# ---------------------------------------------------------------------------
def _converted_provenance_enabled() -> bool:
    """ENABLE_CONVERTED_PROVENANCE_STAMP (default OFF — ships DORMANT).

    A price whose AMOUNT was converted must not end up wearing a member of
    ``price_service._GENUINE_BH_SOURCE_METHODS``. A genuine label buys four
    things a converted figure has not earned: the 7d genuine ``price_cache_ttl``,
    the genuine authority tier in ``_select_best``, race-confirmation power in
    ``_confirmed`` (which CANCELS pending genuine scrapers), and a slot in the
    genuine-BH-share KPI.

    The extractor is already honest — ``extract_price_from_html`` relabels a
    converted price ``converted_usd`` on every branch (JSON-LD / microdata / OG /
    Woo, ENABLE_JSONLD_FIRST). Four sites in THIS module then overwrite that
    label with a genuine-set string, and this flag is what stops them:

      (1) ``_curl_scraper`` — the candidate ``source_method`` is unconditionally
          ``page_scrape_jsonld`` even when ``raw_data`` says ``converted_usd``.
          (raw_data survives here, so ``_is_genuine_bh_candidate`` already says
          no; the candidate label itself is still a lie.)
      (2) ``_firecrawl_scraper`` — ``price["source_method"] = "firecrawl"``
          STOMPS raw_data BEFORE ``_is_genuine_bh_candidate`` reads it.
      (3) ``_scrapedo_scraper`` — same, with ``scrapedo_rendered``.
      (4) ``_finalize_fan_winner`` via ``_fan_winner_source_method`` — clobbers
          raw_data's label with the candidate rank-name, so a converted winner
          is banked by ``_persist_genuine_price`` at the genuine TTL.

    Rank / ``_RANK_*`` constants are deliberately UNTOUCHED, so within-tier
    ordering does not shift; the only ordering effect is the authority tier the
    honest label was always supposed to produce. No new string enters
    ``_GENUINE_BH_SOURCE_METHODS`` or the eval mirror.

    Default OFF and flag-OFF is byte-identical at all four sites. Read PER CALL
    from os.getenv (the ``price_service.exact_gate_enabled`` idiom) so Railway
    can flip it without a restart, and NEVER cached at import.
    """
    return os.getenv("ENABLE_CONVERTED_PROVENANCE_STAMP", "false").strip().lower() in (
        "true", "1", "yes", "on",
    )


def _fan_winner_source_method(best: Dict[str, Any]) -> str:
    """The ``source_method`` ``_finalize_fan_winner`` stamps on the winning price.

    Legacy (flag OFF): the candidate's rank-name, defaulting to ``page_scrape``.
    Flag ON: an honest converted label on the winner's own ``raw_data`` is kept
    instead of being clobbered by that rank-name.
    """
    legacy = best.get("source_method", "page_scrape")
    if not _converted_provenance_enabled():
        return legacy
    raw_sm = ((best.get("raw_data") or {}).get("source_method") or "")
    if "converted" in raw_sm:
        return raw_sm
    return legacy


async def _curl_scraper(
    url: str, full_name: str, currency: str, retailer_domain: str
) -> Optional[Dict[str, Any]]:
    """Wrap fetch_page_price() to return a fan_out candidate dict.

    fan_out_price_lookup expects `{value, source_method, rank, raw_data}`.
    fetch_page_price returns the legacy `{amount, currency, retailer, ...}`
    price dict — translate the shape here so the existing scraper stays
    untouched.
    """
    try:
        # US IN-STOCK-FIRST: two page readers assume 'in stock'; ask what the page itself says.
        _stock_out = [] if _ps_mod.in_stock_first_enabled() else None
        page_price = await fetch_page_price(
            url, full_name, currency, **({"stock_out": _stock_out} if _stock_out is not None else {}))
    except Exception as e:  # noqa: BLE001
        # R-W18 (W1-8b) — INFO, retailer label only, never the URL.
        logger.info(
            f"[ADAPTER DROP] fanout:curl:{retailer_domain}: ERROR {type(e).__name__}: {_safe_exc(e)}"
        )
        return None
    if page_price is None:
        # R-W18 fixer (W1-8b, adversary defect 1) — THE production fetch-failure
        # shape: curl_fetch_html_same_site swallows every transport error (WARNING
        # + None) and a wall / non-2xx / blocked URL is a quiet None, so the
        # `except` above only ever sees a bug. None = no HTML was obtained; a MISS
        # is `{"_got_html": True}` (HTML, no price). Logging only: returns None.
        logger.info(f"[ADAPTER DROP] fanout:curl:{retailer_domain}: FETCH-FAIL no-html")
        return None
    if not page_price or not page_price.get("amount"):
        return None
    page_price.pop("_got_html", None)
    page_price["retailer"] = page_price.get("retailer") or retailer_domain
    # L2 content safety — fan-out curl scraper entry point (Bundle B,
    # team-lead expansion of spec sec 5.2). fetch_page_price() already
    # filters at the HTML-extraction level, but we re-check the candidate
    # surface here so retailer-domain garbling can't slip through.
    from app.services.content_safety_service import get_content_safety_service
    _surface = f"{page_price.get('title', '')} {page_price.get('retailer', '')} {full_name}"
    if not get_content_safety_service().is_text_safe(_surface):
        logger.info("[content_safety] L2 dropped fan-out curl candidate for %s", retailer_domain)
        return None
    # S3 coverage #2 (apple.com-198.9 wrong-scrape) — a GLOBAL-tier domain
    # (apple.com/samsung.com/...) has NO Bahrain storefront, so its scrape can
    # NEVER be a genuine BH shelf price. The prod bug: a US $529 refurbished
    # iPhone 15 (apple.com JSON-LD priceCurrency=USD) was converted to 198.9 BHD
    # and stamped genuine page_scrape_jsonld. Downgrade a global-tier scrape to
    # converted_usd (a converted figure, honestly labeled — kept out of the
    # genuine-BH-share KPI + UI renders "indicative/reference"). Bahrain/gcc-tier
    # and off-registry (None — a discovered BH retailer PDP) keep page_scrape_jsonld.
    _src_method = "page_scrape_jsonld"
    _rank = _RANK_PAGE_SCRAPE_JSONLD
    # #51(a) — the extractor already relabelled a CONVERTED amount converted_usd
    # (extract_price_from_html, every branch). Don't hand it back to the fan-out
    # wearing the genuine rank-name. raw_data is left exactly as the extractor
    # wrote it. Flag OFF: byte-identical (the legacy page_scrape_jsonld stands).
    _extractor_method = (page_price.get("source_method") or "")
    if _converted_provenance_enabled() and "converted" in _extractor_method:
        _src_method = _extractor_method
    if registry_tier(retailer_domain) == "global" or registry_tier(url) == "global":
        _src_method = "converted_usd"
        page_price["source_method"] = "converted_usd"
        logger.info(
            "[PRICE] global-tier %s curl downgraded page_scrape_jsonld -> converted_usd "
            "(no BH storefront; converted figure only)", retailer_domain,
        )
    return {
        "value": float(page_price["amount"]),
        "source_method": _src_method,
        "rank": _rank,
        "raw_data": page_price,
        **({"stock_page_says": _stock_out[-1]} if _stock_out else {}),
    }


async def _firecrawl_scraper(
    url: str, full_name: str, currency: str, retailer_domain: str
) -> Optional[Dict[str, Any]]:
    """Firecrawl wrapper that checks budget + circuit breaker before firing,
    records usage/failure, and returns the fan_out candidate shape."""
    if not firecrawl_service.is_available():
        return None
    if not await _provider_gate_ok_async("firecrawl"):
        # WS-G G3 — the shared breaker / spent budget starved a render we wanted
        # to fire. Record it ($0, no provider call) so G4 can see breaker
        # contagion. Strictly additive: return value unchanged (None).
        _record_provider_attempt(
            provider="firecrawl", url=url, retailer_domain=retailer_domain,
            status=0, cost=0, outcome="breaker_open", html_kb=0,
            detected_cf=False, elapsed_ms=0,
        )
        return None
    _t0 = time.perf_counter()
    try:
        html, status = await firecrawl_service.scrape_page_with_status(url)
    except Exception as e:  # noqa: BLE001
        # R-W18 (W1-8b) — INFO, retailer label only, never the URL.
        logger.info(
            f"[ADAPTER DROP] fanout:firecrawl:{retailer_domain}: ERROR {type(e).__name__}: {_safe_exc(e)}"
        )
        _record_provider_attempt(
            provider="firecrawl", url=url, retailer_domain=retailer_domain,
            status=0, cost=0, outcome="timeout", html_kb=0, detected_cf=False,
            elapsed_ms=int((time.perf_counter() - _t0) * 1000),
        )
        return None
    _elapsed_ms = int((time.perf_counter() - _t0) * 1000)
    if _debug_timings_enabled():  # INC-SLOW1: one log-only line per returned paid render call
        logger.info("RENDER_CALL_DONE stage=firecrawl host=%s ms=%d outcome=%s",
                    retailer_domain, _elapsed_ms, status)
    _html_kb = (len(html) // 1024) if html else 0
    _detected_cf = _detect_cf_interstitial(html)
    if status == 200:
        record_usage("firecrawl")
    if not html:
        if status != 200:
            # R-W18 fixer (W1-8b, adversary defect 1) — the service swallows its
            # transport errors and returns (None, 0) / (None, <status>), so this,
            # not the `except` above, is where a production fetch failure lands.
            # A 200 without usable HTML is an honest miss and stays silent.
            logger.info(f"[ADAPTER DROP] fanout:firecrawl:{retailer_domain}: FETCH-FAIL status={status}")
        if status in (429, 503) or status == 0:
            record_failure("firecrawl")
        _record_provider_attempt(
            provider="firecrawl", url=url, retailer_domain=retailer_domain,
            status=status, cost=0,
            outcome=("timeout" if status == 0 else "cf_block" if status in (403, 429, 503) else "empty"),
            html_kb=0, detected_cf=False, elapsed_ms=_elapsed_ms,
        )
        return None
    record_success("firecrawl")
    _stock_out = [] if _ps_mod.in_stock_first_enabled() else None  # US IN-STOCK-FIRST
    price = await _extract_price_from_html_maybe_offloaded(
        html, full_name, currency, retailer_domain, url,
        **({"stock_out": _stock_out} if _stock_out is not None else {}),
    )
    if not price or not price.get("amount"):
        _record_provider_attempt(
            provider="firecrawl", url=url, retailer_domain=retailer_domain,
            status=status, cost=0,
            outcome=("cf_block" if _detected_cf else "no_price"),
            html_kb=_html_kb, detected_cf=_detected_cf, elapsed_ms=_elapsed_ms,
        )
        return None
    _record_provider_attempt(
        provider="firecrawl", url=url, retailer_domain=retailer_domain,
        status=status, cost=0, outcome="html", html_kb=_html_kb,
        detected_cf=_detected_cf, elapsed_ms=_elapsed_ms,
    )
    # #51(a) — a CONVERTED amount keeps the extractor's honest converted_usd on
    # BOTH raw_data and the candidate; only a genuine extraction gets the
    # firecrawl / firecrawl_brand_domain pair. Flag OFF: byte-identical.
    _extractor_method = (price.get("source_method") or "")
    if _converted_provenance_enabled() and "converted" in _extractor_method:
        _cand_method = _extractor_method
    else:
        price["source_method"] = "firecrawl"
        _cand_method = "firecrawl_brand_domain"
    price["retailer"] = retailer_domain
    # L2 content safety — Firecrawl Tier 1.5a entry point (Bundle B,
    # team-lead expansion of spec sec 5.2).
    from app.services.content_safety_service import get_content_safety_service
    _surface = f"{price.get('title', '')} {retailer_domain} {full_name}"
    if not get_content_safety_service().is_text_safe(_surface):
        logger.info("[content_safety] L2 dropped Firecrawl candidate for %s", retailer_domain)
        return None
    return {
        "value": float(price["amount"]),
        "source_method": _cand_method,
        "rank": _RANK_FIRECRAWL_BRAND_DOMAIN,
        "raw_data": price,
        **({"stock_page_says": _stock_out[-1]} if _stock_out else {}),
    }


async def _scrapedo_scraper(
    url: str, full_name: str, currency: str, retailer_domain: str
) -> Optional[Dict[str, Any]]:
    """Scrape.do wrapper — residential proxy fallback for SPA pages."""
    if not scrapedo_service.is_available():
        return None
    if not await _provider_gate_ok_async("scrapedo"):
        # WS-G G3 — breaker/budget starved a render we wanted to fire ($0).
        _record_provider_attempt(
            provider="scrapedo", url=url, retailer_domain=retailer_domain,
            status=0, cost=0, outcome="breaker_open", html_kb=0,
            detected_cf=False, elapsed_ms=0,
        )
        return None
    if not validate_scrape_url(url):
        return None
    _t0 = time.perf_counter()
    try:
        html, status, cost = await scrapedo_service.render_page_with_status(url)
    except Exception as e:  # noqa: BLE001
        # R-W18 (W1-8b) — INFO, retailer label only, never the URL.
        logger.info(
            f"[ADAPTER DROP] fanout:scrapedo:{retailer_domain}: ERROR {type(e).__name__}: {_safe_exc(e)}"
        )
        _record_provider_attempt(
            provider="scrapedo", url=url, retailer_domain=retailer_domain,
            status=0, cost=0, outcome="timeout", html_kb=0, detected_cf=False,
            elapsed_ms=int((time.perf_counter() - _t0) * 1000),
        )
        return None
    _elapsed_ms = int((time.perf_counter() - _t0) * 1000)
    if _debug_timings_enabled():  # INC-SLOW1: one log-only line per returned paid render call
        logger.info("RENDER_CALL_DONE stage=scrapedo host=%s ms=%d outcome=%s",
                    retailer_domain, _elapsed_ms, status)
    _html_kb = (len(html) // 1024) if html else 0
    _detected_cf = _detect_cf_interstitial(html)
    # A7 — meter the REAL credit cost Scrape.do billed (header-derived, fallback
    # 5). cost>0 means a request reached the API and was charged (200 OR a billed
    # non-200 like 400/404/410/429/503); cost==0 is a no-request path (token
    # missing / timeout / generic exception). Record usage for every billed call,
    # not just 200, so the budget meter reflects true spend.
    if cost > 0:
        record_usage("scrapedo", count=cost)
    if not html:
        if status != 200:
            # R-W18 fixer (W1-8b, adversary defect 1) — see _firecrawl_scraper.
            logger.info(f"[ADAPTER DROP] fanout:scrapedo:{retailer_domain}: FETCH-FAIL status={status}")
        if status in (429, 503) or status == 0:
            record_failure("scrapedo")
        _record_provider_attempt(
            provider="scrapedo", url=url, retailer_domain=retailer_domain,
            status=status, cost=cost,
            outcome=("timeout" if status == 0 else "cf_block" if status in (403, 429, 503) else "empty"),
            html_kb=0, detected_cf=False, elapsed_ms=_elapsed_ms,
        )
        return None
    record_success("scrapedo")
    _stock_out = [] if _ps_mod.in_stock_first_enabled() else None  # US IN-STOCK-FIRST
    price = await _extract_price_from_html_maybe_offloaded(
        html, full_name, currency, retailer_domain, url,
        **({"stock_out": _stock_out} if _stock_out is not None else {}),
    )
    if not price or not price.get("amount"):
        _record_provider_attempt(
            provider="scrapedo", url=url, retailer_domain=retailer_domain,
            status=status, cost=cost,
            outcome=("cf_block" if _detected_cf else "no_price"),
            html_kb=_html_kb, detected_cf=_detected_cf, elapsed_ms=_elapsed_ms,
        )
        return None
    _record_provider_attempt(
        provider="scrapedo", url=url, retailer_domain=retailer_domain,
        status=status, cost=cost, outcome="html", html_kb=_html_kb,
        detected_cf=_detected_cf, elapsed_ms=_elapsed_ms,
    )
    # #51(a) — a CONVERTED amount keeps the extractor's honest converted_usd on
    # BOTH raw_data and the candidate. Flag OFF: byte-identical.
    _extractor_method = (price.get("source_method") or "")
    if _converted_provenance_enabled() and "converted" in _extractor_method:
        _cand_method = _extractor_method
    else:
        price["source_method"] = "scrapedo_rendered"
        _cand_method = "scrapedo_rendered"
    price["retailer"] = retailer_domain
    # L2 content safety — Scrape.do Tier 1.5d entry point (Bundle B,
    # team-lead expansion of spec sec 5.2).
    from app.services.content_safety_service import get_content_safety_service
    _surface = f"{price.get('title', '')} {retailer_domain} {full_name}"
    if not get_content_safety_service().is_text_safe(_surface):
        logger.info("[content_safety] L2 dropped Scrape.do candidate for %s", retailer_domain)
        return None
    return {
        "value": float(price["amount"]),
        "source_method": _cand_method,
        "rank": _RANK_SCRAPEDO_RENDERED,
        "raw_data": price,
        **({"stock_page_says": _stock_out[-1]} if _stock_out else {}),
    }


def _should_escalate_price_scrape(
    sources: List[Dict[str, Any]],
    training_estimate: Optional[float] = None,
    brand: Optional[str] = None,
) -> bool:
    """L2.5 — confidence-driven Tier 1.5 escalation gate.

    Replaces the legacy ``is_luxury_brand()`` gate. Now fires for any
    category when Tier 1 Serper data is weak (single source from a low-score
    retailer, sources disagreeing, or a 40%+ deviation from the training
    estimate). ``brand`` is accepted for legacy compat but ignored —
    confidence metrics drive the decision.
    """
    if not sources:
        return True
    confidence = compute_price_confidence(
        sources, training_estimate=training_estimate
    )
    return should_escalate(confidence)


def _sanity_check_thresholds(
    sources: List[Dict[str, Any]],
) -> Tuple[float, float]:
    """B0-B Item 2 — confidence-driven Tier-1/Tier-2 sanity-check band.

    Replaces the legacy ``is_luxury_brand()`` band selection. Returns
    ``(high_threshold, low_threshold)`` for the Tier-3 sanity-check ratio:
    a Tier-1/Tier-2 amount outside ``[low * tier3, high * tier3]`` triggers
    a Tier-3 swap. Low-confidence sources (single weak source / sources
    disagree / low retailer score) get the tighter luxury-equivalent band
    (1.8 / 0.6); medium-or-better confidence gets the looser default
    (2.0 / 0.5).
    """
    confidence = compute_price_confidence(sources)
    if confidence.get("level") == "low":
        return 1.8, 0.6
    return 2.0, 0.5


def _build_escalation_scrapers(
    *,
    candidate_urls: List[Tuple[str, str]],
    full_name: str,
    currency: str,
    scraping_mode: str,
    wave: str = "all",
) -> List[Callable[[dict], Awaitable[Optional[Dict[str, Any]]]]]:
    """Bundle E § Decision 8 — build the scraper list for fan_out_price_lookup().

    `wave` (S3-genuine Approach A part 2 — budget-discipline two-wave split):
      - "curl"   → ONLY the free curl scrapers (the curl-first early-exit wave).
      - "render" → ONLY the paid Firecrawl/Scrape.do scrapers (escalation wave,
                   run ONLY after the curl wave misses — Ahmed: render not fired
                   every escalation).
      - "all"    → both (legacy single-wave behaviour; kept for callers that
                   don't split).

    For each (url, retailer_domain) pair (Serper-discovered, locale-filtered):
      - A curl scraper (free, fast) — emitted for wave in {curl, all}.
      - Firecrawl + Scrape.do if should_fan_out(url) passes (SCRAPING_MODE gate)
        — emitted for wave in {render, all}.

    Each scraper accepts a `product` dict (ignored — closure captures
    full_name/currency/retailer_domain) and returns either None or a
    `{value, source_method, rank, raw_data}` candidate. fan_out_price_lookup
    races them, applies select-best, cancels pending on confirm.
    """
    want_curl = wave in ("curl", "all")
    want_render = wave in ("render", "all")
    scrapers: List[Callable[[dict], Awaitable[Optional[Dict[str, Any]]]]] = []
    # S3 coverage #3 (skin-002 timeout trim) — the render wave fires a
    # Firecrawl+Scrape.do PAIR per is_render_only candidate. A skincare query
    # discovers several BH SPAs (bolo/nasserpharmacy/boutiqaat); rendering ALL of
    # them is 6+ slow calls, and the lower-weight ones 429/timeout (measured:
    # scrapedo 429 -> circuit-trip) and eat the 12s budget even though the
    # highest-weight genuine source confirms (rank 90 -> fan_out cancels the
    # rest). candidate_urls is pre-ordered bahrain->official->authorized->gcc by
    # source_weight, so capping the render fan-out to the FIRST N distinct
    # is_render_only domains keeps the genuine win (bolo, first) + drops the
    # redundant slow tail. The free curl wave is UNCAPPED (curl is cheap+fast).
    _render_domains_used: set = set()
    for url, retailer_domain in candidate_urls:
        banned = not validate_scrape_url(url)  # D03c: it counts below and is never read
        if banned and not _keeps_its_place(url):
            continue
        # S3-genuine (is_render_only INCLUSION side, Approach A): a JS-SPA source
        # (alosra/nasserpharmacy/bn.boots/bolo/megamart) yields nothing on a
        # static curl — SKIP it in the curl wave (wasted fetch) and let the render
        # wave below handle it (the two-sided render-tier inclusion).
        _render_only = is_render_only_domain(retailer_domain) or is_render_only_domain(url)
        if want_curl and not _render_only and not banned:
            # Curl scrape — always free.
            async def _curl_with_args(_product, _url=url, _retailer=retailer_domain):
                return await _curl_scraper(_url, full_name, currency, _retailer)
            scrapers.append(_curl_with_args)

        # Firecrawl + Scrape.do — Fix B (prod rollback 2026-06-14): the render
        # wave fires ONLY for is_render_only BH-registry domains. THE PROD BUG was
        # render firing on gl=us GLOBAL organic URLs (samsung.com/us, amazon.ae —
        # harvested from the official/gcc tiers) via should_fan_out=True-in-hard-
        # mode → 6+ slow render calls → blew the 15s price cap → price None. An
        # is_render_only BH SPA (nasserpharmacy/bn.boots/...) genuinely needs
        # render (curl yields nothing); a global URL never does (the parked
        # converted_usd is the answer). should_fan_out still applies on top (soft
        # mode / SCRAPING_MODE gate) for the is_render_only set.
        if (
            want_render
            and _render_only
            and firecrawl_service.should_fan_out(url, mode=scraping_mode)
        ):
            # S3 coverage #3 — cap render fan-out to the top-N distinct domains.
            _rdom = (retailer_domain or url).replace("www.", "").lower()
            if (
                _rdom not in _render_domains_used
                and len(_render_domains_used) >= _RENDER_WAVE_MAX_DOMAINS
            ):
                continue  # render-domain budget spent — skip the slow tail
            _render_domains_used.add(_rdom)
            if banned:
                continue

            async def _fc_with_args(_product, _url=url, _retailer=retailer_domain):
                return await _firecrawl_scraper(_url, full_name, currency, _retailer)
            scrapers.append(_fc_with_args)

            async def _sd_with_args(_product, _url=url, _retailer=retailer_domain):
                return await _scrapedo_scraper(_url, full_name, currency, _retailer)
            scrapers.append(_sd_with_args)

    return scrapers


# DEPRECATED — use _build_escalation_scrapers; remove in Bundle C.
# Legacy name retained for one release so existing monkeypatch tests
# (test_fan_out_integration.py) keep working without simultaneous churn.
_build_luxury_scrapers = _build_escalation_scrapers


def _is_pdp_link(link: str) -> bool:
    """True iff `link` looks like a product-detail page (not a search/category
    page). BH retailers use `/product/<slug>` PDPs; a `?q=`/`/c/` path is a
    search or category listing (no single price)."""
    if not link:
        return False
    low = link.lower()
    if "/product/" in low or "/p/" in low or "/products/" in low:
        return True
    return False


def _harvest_candidate_urls(
    results_by_tier: Dict[str, Any],
    official_domain: Optional[str],
    category: str,
    query_name: str = "",
) -> List[Tuple[str, str, str, float]]:
    """B.0 (Lane F1) — order Serper discovery results into a candidate pool.

    Priority order: **bahrain (registry) -> official -> authorized -> gcc**.
    Returns `(link, domain_label, route, source_weight)` per candidate; the
    caller derives the legacy `(link, label)` `candidate_urls` shape and uses
    `route`/`source_weight` for `source_trace` observability (F1.4).

    `query_name` (S3 electronics-authority prong b) — when set, a harvested
    bahrain PDP whose title is a different model-line VARIANT than the query
    (variant_mismatch) is rejected, so an "iPhone 15" query never harvests the
    sharafdg "iPhone 15 Pro Max" PDP.

    Gating (registry-first, legacy-fallback — Dispatcher invariant #1):
    - bahrain tier: a link enters ONLY when `score_source(link, category) >= 1.5`
      (registry membership IS the counterfeit whitelist — unknown domains score
      0.5 and are rejected).
    - authorized / gcc tiers: registry pass (`score_source >= 1.5`) OR legacy
      whitelist membership (`OFFICIAL_BRAND_DOMAINS` / `AUTHORIZED_LUXURY_RETAILERS`
      / `GCC_LUXURY_RETAILERS`). The legacy sets remain the fallback path while
      we watch the registry win in `source_trace` before deleting them.
    - official tier: the existing same-domain check against `official_domain`.
    """
    harvested: List[Tuple[str, str, str, float]] = []
    _seen_links: set = set()

    def _try_bh_candidate(link: str, title: str = ""):
        """Gate + append one bahrain-tier candidate (primary link or sitelink)."""
        if not link or link in _seen_links:
            return
        if not validate_scrape_url(link) and not _keeps_its_place(link):
            return
        # S2 I2.5 — review-only registry domains carry no prices.
        if source_usage(link, category) == "review":
            return
        # S3 electronics-authority (prong b) — reject a wrong model-line variant
        # PDP (sharafdg "iPhone 15 Pro Max" for an "iPhone 15" query).
        if query_name and title and variant_mismatch(query_name, title):
            return
        weight = score_source(link, category)
        if weight >= 1.5:
            _seen_links.add(link)
            link_domain = urlparse(link).netloc.replace("www.", "").lower()
            harvested.append((link, link_domain, "registry", weight))

    # --- Bahrain registry tier (NEW, harvested FIRST) ---
    bh = results_by_tier.get("bahrain")
    if bh and bh.get("organic"):
        # DM-3 (WS-3) — DOMAIN DIVERSITY, not result count. build_site_discovery_query
        # queries up to 8 distinct BH registry domains (limit=8); the top-4 organic
        # results are often 1-2 dominant domains, so a genuine registry PDP from one
        # of the OTHER queried domains lands at position 5-8 and was silently
        # dropped. Read 8 so those domains' PDPs are in-window. The gate below
        # (validate_scrape_url + review-only + variant_mismatch + weight>=1.5)
        # still rejects noise at the new positions. Bahrain-only scope — the
        # official [:2] / authorized / gcc windows are unchanged.
        for item in bh["organic"][:8]:
            _try_bh_candidate(item.get("link", ""), item.get("title", ""))
            # S3 electronics-authority (prong b, piece 1) — ALSO harvest PDP
            # SITELINKS. The genuine sharafdg base PDP often ranks only as a
            # nested sitelink under a search/category result; organic[].link-only
            # missed it (prod-verify root cause 2). Take only PDP-shaped sitelinks.
            for sl in (item.get("sitelinks") or []):
                if isinstance(sl, dict) and _is_pdp_link(sl.get("link", "")):
                    _try_bh_candidate(sl.get("link", ""), sl.get("title", ""))

    # --- Official brand domain (same-domain check preserved) ---
    if official_domain and "official" in results_by_tier:
        official_results = results_by_tier["official"]
        if official_results and official_results.get("organic"):
            for organic_item in official_results["organic"][:2]:
                link = organic_item.get("link")
                if not link or not (validate_scrape_url(link) or _keeps_its_place(link)):
                    continue
                link_domain = urlparse(link).netloc.replace("www.", "").lower()
                od = official_domain.lower()
                if link_domain == od or link_domain.endswith("." + od):
                    harvested.append(
                        (link, official_domain, "official", score_source(link, category))
                    )

    # --- Authorized retailers (registry-first, legacy-fallback) ---
    if "authorized" in results_by_tier:
        retailer_results = results_by_tier["authorized"]
        if retailer_results and retailer_results.get("organic"):
            for item in retailer_results["organic"][:5]:
                link = item.get("link", "")
                if not link:
                    continue
                if source_usage(link, category) == "review":
                    continue  # S2 I2.5 — review-only domain, no prices
                link_domain = urlparse(link).netloc.replace("www.", "")
                weight = score_source(link, category)
                if weight >= 1.5:
                    harvested.append((link, link_domain, "registry", weight))
                elif (
                    link_domain in AUTHORIZED_LUXURY_RETAILERS
                    or link_domain in OFFICIAL_BRAND_DOMAINS
                ):
                    harvested.append((link, link_domain, "legacy_fallback", weight))

    # --- GCC retailers (registry-first, legacy-fallback) ---
    if "gcc" in results_by_tier:
        gcc_results = results_by_tier["gcc"]
        if gcc_results and gcc_results.get("organic"):
            for item in gcc_results["organic"][:3]:
                link = item.get("link", "")
                if not link:
                    continue
                if source_usage(link, category) == "review":
                    continue  # S2 I2.5 — review-only domain, no prices
                link_domain = urlparse(link).netloc.replace("www.", "")
                weight = score_source(link, category)
                if weight >= 1.5:
                    harvested.append((link, link_domain, "registry", weight))
                elif link_domain in GCC_LUXURY_RETAILERS:
                    harvested.append((link, link_domain, "legacy_fallback", weight))

    # S3-genuine (team-lead live probe 2026-06-14) — BH-LOCALE FILTER. Serper
    # `site:` discovery returns mixed-locale results for the multi-locale BH
    # registry domains; score_source matches by domain and IGNORES the locale
    # path, so an extra.com/en-sa/ (SAR) page scores 3.0 and would be scraped →
    # a Saudi price. Drop any candidate carrying a non-BH GCC locale segment
    # BEFORE it enters candidate_urls/fan_out (the genuine /en-bh/ PDP Serper
    # also returns survives and extracts BHD). No rewrite (SKUs differ per
    # locale). Applies across ALL tiers in one place.
    # S3 Lulu BH-locale (2026-06-14) — a wrong-locale URL on an ALLOW-SET
    # same-slug retailer (Lulu) is REWRITTEN to /en-bh/ and kept (the BH store
    # serves the same slug in BHD: Nutella 3.34 / Maybelline 7.825 / H&S 1.59 /
    # Centrum 12.09). Everything else is dropped as before (sharafdg/extra SKU
    # IDs differ per locale → no rewrite). $0 — reuses the discovered URL.
    filtered: List[Tuple[str, str, str, float]] = []
    _dropped = 0
    _rewritten = 0
    _dropped_listing = 0
    _seen_f: set = set()
    for h in harvested:
        # D8 (genuine-bh-latency bundle, be-sourcing WS3) — drop category/search/
        # listing surfaces BEFORE the render wave. A listing page has no single
        # PDP price to extract; a render credit would be wasted, or a "from N"
        # listing figure could mis-attribute. Conservative (PDP marker wins) per
        # is_non_pdp_listing_url, so a real PDP is never dropped. Runs across ALL
        # tiers in this one place, ahead of the locale rewrite (a listing URL is
        # not worth rewriting either).
        #
        # T13 (team-lead ruling) — EXEMPT the OFFICIAL tier. D8's intent was to
        # drop wrong-region MARKETPLACE listing/category pages (noon /egypt,
        # generic /collections), NOT to second-guess an official-brand domain. An
        # official-brand /shop/ URL (e.g. apple.com/shop/iphone-15) is the MOST
        # AUTHORITATIVE source per the price philosophy (official > authorized >
        # marketplace) — dropping it to a marketplace/converted fallback is exactly
        # the wrong trade. Gate on the harvest route ("official") OR official-domain
        # membership so the listing drop never removes an official-brand URL. The
        # wrong-locale drop below STAYS tier-agnostic (a wrong-region official URL
        # is still wrong-region).
        _is_official = h[2] == "official" or h[1] in OFFICIAL_BRAND_DOMAINS
        if not _is_official and is_non_pdp_listing_url(h[0]):
            _dropped_listing += 1
            continue
        if not is_wrong_locale_url(h[0]):
            if h[0] not in _seen_f:
                _seen_f.add(h[0]); filtered.append(h)
            continue
        bh_url = rewrite_to_bh_locale(h[0])
        if bh_url and bh_url not in _seen_f:
            _seen_f.add(bh_url)
            filtered.append((bh_url, h[1], h[2], h[3]))
            _rewritten += 1
        else:
            _dropped += 1
    if _dropped or _rewritten or _dropped_listing:
        logger.info(
            "[PRICE] BH-locale filter: dropped %d wrong-locale, %d non-PDP listing, "
            "rewrote %d to /en-bh/",
            _dropped, _dropped_listing, _rewritten,
        )
    return filtered


# ============================================================================
# B5 (genuine-price KPI Wave B) — ORGANIC PDP HARVEST.
#
# The curl fan_out candidate_urls came EXCLUSIVELY from the Serper `site:`
# discovery on registry rows above. But those SAME already-fetched discovery
# responses carry ORGANIC results with PDP-shaped URLs on BH/GCC retail
# domains that the per-tier windows drop — live capture (Tom Ford Oud Wood,
# gl=bh): a bahrain.ounass.com organic result with STRUCTURED
# {"currency": "BHD", "price": 119.75} extras and an alhajisbahrain.com PDP
# with BHD in the snippet, while shopping gl=bh returned 0 items.
# (serper_service.search_web returns the RAW Serper JSON — the rich-result
# extras are NOT stripped, so they're already threaded into results_by_tier.)
#
# Harvest rules (bounded + fail-closed):
#   (a) NOT a listing/search URL (is_non_pdp_listing_url AND the
#       price_service._is_listing_url wrapper must BOTH be False), AND
#       PDP-SHAPED (BF5, sweep OR-8 side-note): the last path segment must be
#       product-y — a digit, >=3 hyphens, or a /p/ marker (derived from the
#       real ounass/sharafdg/extra/noon/namshi/footlocker PDP shapes). A
#       trailing-slash category-browse page (bahrain.ounass.com/women/beauty/
#       fragrance/) clears BOTH global listing classifiers but has no product
#       slug — it wasted a cap slot. HARVEST-side check ONLY; the global
#       is_non_pdp_listing_url consumed by the fan_out/display gates is
#       deliberately untouched;
#   (b) on a BH/GCC RETAIL domain: registry tier "bahrain"/"gcc"
#       (source_router lookup — the registry IS the derived GCC allowlist),
#       OR a .bh TLD, OR a bahrain.-prefixed host, OR (BF5, sweep OR-8) a
#       BH-locale PATH (/bahrain-en, /bahrain-ar, /bh-en, /bh-ar) on an https
#       host — namshi.com serves BH exclusively under /bahrain-en/ with an
#       off-registry host (catalog row dead → tier None), same trust level as
#       the bahrain. prefix. A "global"-tier domain (amazon.com / sephora.com
#       / fragrantica.com) NEVER harvests — the path evidence sits BELOW the
#       global-tier rejection — and an off-registry .com without BH evidence
#       (reddit / youtube / tomfordbeauty.com) fails closed;
#   (c) prioritized: structured extras currency==BHD with a price FIRST, then
#       BHD-in-snippet, then registry-domain, then the remaining BH-marked.
#
# Cap _ORGANIC_PDP_HARVEST_CAP BEFORE merging; dedupe (fragment-stripped) vs
# the site:-discovery URLs; the merged pool feeds the UNCHANGED fan_out
# gates — the PDP JSON-LD + exact-identity + availability checks verify the
# price on the real PDP. The structured snippet price is a PRIORITY signal
# ONLY — never served, never cached (the fan_out plausibility guards in
# _finalize_fan_winner already sanity-band the extracted price; threading a
# per-URL band into the fan_out result shape was judged not cheap → skipped).
# Zero extra Serper calls: the harvest only READS results_by_tier.
#
# Flag ENABLE_ORGANIC_PDP_HARVEST (default ON). OFF → no harvest,
# candidate_urls byte-identical to the pre-B5 pool.
# ============================================================================

_ORGANIC_PDP_HARVEST_CAP = 4


def _organic_pdp_harvest_enabled() -> bool:
    """True iff the organic PDP harvest is active (default ON). Read per-call
    (not cached) so an env flip / monkeypatch takes effect immediately —
    mirrors price_service.exact_gate_enabled."""
    return os.getenv("ENABLE_ORGANIC_PDP_HARVEST", "true").strip().lower() not in (
        "false", "0", "no", "off", "",
    )


def _early_specs_stash_enabled() -> bool:
    """Launch degradation fix (2026-07-06) — True iff the early identity+specs
    stash is active (default ON). Read per-call (not cached) so an env flip /
    monkeypatch takes effect immediately — mirrors _organic_pdp_harvest_enabled.

    When ON, `_fetch_product_data` registers each product's `result` dict into a
    per-request buffer the instant it is built and writes `result['specs']` from a
    specs-task done-callback the moment specs land — so a hard-cap cancel DURING
    the Phase-1 gather (both local-brand prices hanging) can still salvage the
    completed specs into a best-available PARTIAL instead of a bare 503/TIMEOUT.
    When OFF the buffer is never populated, the partial paths fall back to an empty
    list, and BOTH the sync and streaming timeout handlers return their exact
    pre-fix bodies (byte-identical rollback lever)."""
    return os.getenv("ENABLE_EARLY_SPECS_STASH", "true").strip().lower() not in (
        "false", "0", "no", "off", "",
    )


def _park_listing_url_tier1_enabled() -> bool:
    """Local-house coverage (2026-07-08) — True iff a GENUINE Tier-1 Serper-shopping
    price whose URL is a LISTING/search URL (Google-Shopping "local" ibp=oshop /
    prds=localA, never a merchant PDP) is PARKED as a fallback instead of short-
    circuiting the cascade (default ON). Read per-call so a flip/monkeypatch is
    immediate (mirrors _early_specs_stash_enabled).

    Such a price is NON-showable at the display chokepoint (is_price_showable pends
    a listing URL), so short-circuiting on it GUARANTEES a price-pending AND blocks
    the real-PDP direct adapters (woo/shopify/algolia — e.g. the alibaksh/
    fragrancebh BHD price for the local Arabic houses) that could serve a SHOWABLE
    genuine price. Parking it lets the cascade reach those adapters; if they miss,
    the parked price still returns (pends, same as before). OFF -> the legacy
    genuine short-circuit fires for a listing URL too (byte-identical)."""
    return os.getenv("ENABLE_PARK_LISTING_URL_TIER1", "true").strip().lower() not in (
        "false", "0", "no", "off", "",
    )


def _discovery_url_of(price: Any) -> str:
    """W4-2 — the split-off SEARCH url a shopping price carries in the private
    ``_discovery_url`` key, or "".

    Reads the key UNCONDITIONALLY — no flag read (Fable ruling R3): only
    ``extract_price_from_shopping`` / the stash mirror write the key, and only
    with ENABLE_SHOPPING_DISCOVERY_URL_SPLIT on, so with the flag OFF the key
    never exists and this is always "". A flag read here would only add a
    mid-request rollback race (the row already split, the guard re-mints)."""
    if not isinstance(price, dict):
        return ""
    return str(price.get("_discovery_url") or "")


# BF5 (sweep OR-8) — BH-locale URL-path prefixes that mark a page as the
# retailer's BAHRAIN storefront (namshi.com/bahrain-en, boutiqaat-style
# /bh-en). Anchored + segment-bounded: "/bahrain-english-deals" or a mid-path
# occurrence never matches; /saudi-en, /uae-ar, ... never gain BH status.
_BH_LOCALE_PATH_RE = re.compile(r"^/(?:bahrain|bh)-(?:en|ar)(?:/|$)")

# Wave D polish (review W1) — NON-RETAIL ORGANIC-HARVEST BLOCKLIST. A user-
# classifieds host (used-goods/private listings with self-asserted Product
# JSON-LD — never a retailer shelf price) or a price-comparison aggregator
# (a cross-store min) must NEVER harvest: dubizzle.com.bh stayed eligible
# via the pre-existing .bh-TLD trust rung, and the four CV3-demoted catalog
# rows remain in the deliberately ANY-status locale-path anchor below. This
# set OVERRIDES every trust rung in _organic_host_bh_gcc_retail (registry
# tier, .bh TLD, bahrain. prefix, BH-locale path), suffix-aware. MIRRORS
# scripts/build_source_registry_data._NON_RETAIL_DOMAINS (the F6+CV3
# generator skip set) — duplicated rather than imported so the deployed
# service never depends on the scripts/ package; the parity pin in
# tests/test_wave_d_cv_polish.py keeps the two sets from drifting.
_ORGANIC_NON_RETAIL_DOMAINS = frozenset({
    "pricena.com", "kanbkam.com",                    # F6 aggregators
    "labeb.com", "comparebh.com",                    # CV3 aggregators
    "opensooq.com", "dubizzle.com", "dubizzle.com.bh", "olx.com",  # classifieds
})

# Wave C (re-sweep RS6) — the BH-locale PATH rung additionally requires the
# host to be a REGISTRY-KNOWN retail domain: any row of the consolidated
# BH/GCC catalog file regardless of status (a "dead" catalog row — namshi —
# still names a REAL retailer whose BH storefront the path marks) plus the
# runtime SOURCE_REGISTRY literals. A URL path is controllable by ANY site
# operator, so pre-RS6 an SEO fake ("best-bahrain-prices.com/bahrain-en/…")
# entered the fan_out pool where it previously failed closed. Lazy-loaded
# once; a missing/unreadable catalog fails CLOSED (empty set → the path rung
# never grants).
_BH_LOCALE_KNOWN_DOMAINS: Optional[frozenset] = None


def _bh_locale_known_retail_domains() -> frozenset:
    global _BH_LOCALE_KNOWN_DOMAINS
    if _BH_LOCALE_KNOWN_DOMAINS is None:
        domains: set = set()
        try:
            from app.services.source_router import (
                SOURCE_REGISTRY,
                _CATALOG_DATA_PATH,
            )
            for s in SOURCE_REGISTRY:
                domains.add(s.domain.replace("www.", "").lower())
            if _CATALOG_DATA_PATH.exists():
                rows = json.loads(_CATALOG_DATA_PATH.read_text(encoding="utf-8"))
                for row in rows if isinstance(rows, list) else []:
                    if isinstance(row, dict):
                        d = str(row.get("domain") or "").strip().lower()
                        if d.startswith("www."):
                            d = d[4:]
                        if d:
                            domains.add(d)
        except Exception as exc:  # noqa: BLE001 — fail-closed on any load error
            logger.warning(
                "[PRICE] BH-locale known-domain load failed (%s) — "
                "path evidence disabled", exc,
            )
        _BH_LOCALE_KNOWN_DOMAINS = frozenset(domains)
    return _BH_LOCALE_KNOWN_DOMAINS


def _bh_locale_host_registry_known(host: str) -> bool:
    """True iff `host` (lowered, www-stripped) suffix-matches a catalog/literal
    retail domain — the source_router suffix semantics (a regional subdomain
    counts under its apex)."""
    known = _bh_locale_known_retail_domains()
    return any(host == d or host.endswith("." + d) for d in known)


def _organic_host_bh_gcc_retail(host: str, path: str = "") -> Tuple[bool, bool]:
    """(eligible, registry_known) for `host` (lowered, www-stripped) as a
    BH/GCC RETAIL domain. Fail-closed: a registry "global" tier (amazon.com /
    sephora.com) and any unmarked off-registry .com are NOT eligible.

    `path` (BF5, sweep OR-8) — the URL path, passed by the harvester ONLY for
    https links: a BH-locale prefix (/bahrain-en, /bahrain-ar, /bh-en, /bh-ar)
    is BH-retail evidence at the SAME trust level as the bahrain. host prefix
    (off-registry rung, registry_known=False). It sits BELOW the global-tier
    rejection, so amazon.com/bahrain-en stays excluded; en-sa.ounass.com keeps
    its gcc REGISTRY eligibility exactly as before (the path is irrelevant
    there). Wave C (RS6): the path rung fires only for a registry-KNOWN retail
    domain (catalog row of ANY status — namshi's dead row qualifies; an
    arbitrary off-registry .com with a crafted /bahrain-en/ path does not).

    Wave D polish (review W1): a NON-RETAIL host (classifieds/aggregator,
    _ORGANIC_NON_RETAIL_DOMAINS) is refused BEFORE any trust rung — a
    dubizzle.com.bh listing must never harvest, regardless of its .bh TLD,
    a BH-locale path, or a (re-promoted) catalog row."""
    if not host:
        return False, False
    if any(host == d or host.endswith("." + d)
           for d in _ORGANIC_NON_RETAIL_DOMAINS):
        return False, False
    tier = registry_tier(host)
    if tier in ("bahrain", "gcc"):
        return True, True
    if tier == "global":
        return False, False
    # Off-registry: explicitly-BH hosts, or a BH-locale path on an https host
    # (the caller passes path="" for non-https) belonging to a catalog-known
    # retailer (RS6).
    if host.endswith(".bh") or host.startswith("bahrain."):
        return True, False
    if (path and _BH_LOCALE_PATH_RE.match(path.lower())
            and _bh_locale_host_registry_known(host)):
        return True, False
    return False, False


def _harvest_pdp_shaped(path: str) -> bool:
    """BF5 (sweep OR-8 side-note) — HARVEST-side PDP-shape check: the last
    path segment must look like a product slug. Derived from the real PDP
    shapes the harvest serves (all pinned in test_organic_pdp_harvest):
      - a /p/ marker anywhere (extra /p/100350333, noon .../N70115213V/p/,
        namshi .../ZED...Z/p/, boutiqaat /bh-en/p/...), OR
      - a digit in the last segment (ounass shop-...-207578119_242.html,
        sharafdg /product/apple-iphone-15-.../), OR
      - >=3 hyphens in the last segment (footlocker
        /en/buy-adidas-samba-og-mens-shoes-white — digit-less slugs).
    A category-browse page (/women/beauty/fragrance/) has none of these.
    Deliberately NOT part of the global is_non_pdp_listing_url — this bounds
    only which organic results spend harvest cap slots (fail direction =
    over-exclusion, which the fail-closed harvest already accepts)."""
    p = (path or "").lower()
    if "/p/" in p or p.rstrip("/").endswith("/p"):
        return True
    seg = p.rstrip("/").rsplit("/", 1)[-1]
    return any(ch.isdigit() for ch in seg) or seg.count("-") >= 3


def _keeps_its_place(link: str) -> bool:
    """D03c: True for a product page on a banned host. It stands in the pool and counts
    against every limit as before, so that no other page moves up into its place, and
    ``_build_escalation_scrapers`` hands it to no reader. ENABLE_DATA_GUARDS_V2 on: it
    has no place (D03)."""
    return (
        not data_guards_v2_enabled() and is_denied_url(link) and is_product_url(link)
    )


def _harvest_organic_pdp_candidates(
    results_by_tier: Dict[str, Any],
    category: str,
    existing_urls: Optional[set] = None,
    query_name: str = "",
    cap: int = _ORGANIC_PDP_HARVEST_CAP,
) -> List[Tuple[str, str, str, float]]:
    """Mine the already-fetched discovery organic results for BH/GCC retail
    PDPs. Returns `(link, domain_label, "organic_harvest", weight)` rows in
    priority order (structured-BHD → BHD-snippet → registry → BH-marked),
    capped at `cap`, deduped (fragment-stripped) against `existing_urls` and
    within itself. Flag-OFF or empty input → []. Never raises."""
    if not _organic_pdp_harvest_enabled():
        return []
    from app.services.price_service import _is_listing_url

    seen: set = set(existing_urls or ())
    # (priority, insertion_order, link, host, weight)
    rows: List[Tuple[int, int, str, str, float]] = []
    order = 0

    def _consider(raw_link: str, title: str, snippet: str,
                  extras_currency: Any, extras_price: Any) -> None:
        nonlocal order
        link = (raw_link or "").split("#", 1)[0]
        if not link or link in seen:
            return
        if not validate_scrape_url(link) and not _keeps_its_place(link):
            return
        # (a) PDP-shaped: BOTH listing classifiers must clear it.
        if is_non_pdp_listing_url(link) or _is_listing_url(link):
            return
        # Same locale safety the site:-discovery pool gets (wrong-GCC-locale
        # pages carry SAR/AED/... — never BH shelf prices).
        if is_wrong_locale_url(link):
            return
        try:
            parsed = urlparse(link)
        except (ValueError, TypeError):
            return
        host = (parsed.netloc or "").lower()
        if host.startswith("www."):
            host = host[4:]
        path = parsed.path or ""
        # (a, BF5) PDP-shaped: a category-browse page clears both listing
        # classifiers but has no product slug — never spend a cap slot on it.
        if not _harvest_pdp_shaped(path):
            return
        # (b) BH/GCC retail domain gate (fail-closed). BH-locale PATH evidence
        # (namshi.com/bahrain-en) counts only on https links (BF5, OR-8).
        eligible, registry_known = _organic_host_bh_gcc_retail(
            host,
            path=path if (parsed.scheme or "").lower() == "https" else "",
        )
        if not eligible:
            return
        # S2 I2.5 — review-only registry domains carry no prices.
        if source_usage(link, category) == "review":
            return
        # Wrong model-line variant PDP (an "iPhone 15" query never harvests
        # the "iPhone 15 Pro Max" PDP) — same gate as the site: harvest.
        if query_name and title and variant_mismatch(query_name, title):
            return
        # (c) priority buckets.
        if extras_currency == "BHD" and isinstance(extras_price, (int, float)) \
                and extras_price > 0:
            priority = 0  # structured BHD extras
        elif "bhd" in (snippet or "").lower():
            priority = 1  # BHD in the snippet
        elif registry_known:
            priority = 2  # registry bahrain/gcc domain
        else:
            priority = 3  # BH-marked off-registry (.bh / bahrain.-prefix)
        seen.add(link)
        rows.append((priority, order, link, host, score_source(link, category)))
        order += 1

    try:
        tier_results = [
            r for r in (results_by_tier or {}).values() if isinstance(r, dict)
        ]
        # Pass 1 — top-level organic links (they carry the extras + snippet).
        for result in tier_results:
            for item in (result.get("organic") or []):
                if not isinstance(item, dict):
                    continue
                _consider(
                    item.get("link", ""), item.get("title", ""),
                    item.get("snippet", ""), item.get("currency"),
                    item.get("price"),
                )
        # Pass 2 — PDP-shaped sitelinks (a genuine PDP often ranks only as a
        # nested sitelink; no extras/snippet inheritance from the parent).
        for result in tier_results:
            for item in (result.get("organic") or []):
                if not isinstance(item, dict):
                    continue
                for sl in (item.get("sitelinks") or []):
                    if not isinstance(sl, dict):
                        continue
                    sl_link = (sl.get("link") or "").split("#", 1)[0]
                    if not _is_pdp_link(sl_link):
                        continue
                    _consider(sl_link, sl.get("title", ""), "", None, None)
    except Exception as e:  # noqa: BLE001 — harvest is additive, never fatal
        logger.warning(f"[PRICE] organic PDP harvest failed: {e}")
        return []

    rows.sort(key=lambda r: (r[0], r[1]))
    return [
        (link, host, "organic_harvest", weight)
        for _p, _o, link, host, weight in rows[:cap]
    ]


def _merge_organic_pdp_harvest(
    candidate_urls: List[Tuple[str, str]],
    harvested: List[Tuple[str, str, str, float]],
    results_by_tier: Dict[str, Any],
    category: str,
    query_name: str,
) -> Tuple[List[Tuple[str, str]], List[Tuple[str, str, str, float]]]:
    """Append the bounded organic PDP harvest to the fan_out pool. The
    site:-discovery rows keep their order and LEAD the pool; the harvest rows
    are appended (deduped) so the existing fan_out waves/budget caps are
    unchanged. `harvested` grows in lockstep so _finalize_fan_winner can
    route-stamp an organic winner "organic_harvest". Flag-OFF or empty
    harvest → the EXACT input objects are returned (byte-identical pool)."""
    if not _organic_pdp_harvest_enabled():
        return candidate_urls, harvested
    organic = _harvest_organic_pdp_candidates(
        results_by_tier,
        category,
        existing_urls={u for u, _label in candidate_urls},
        query_name=query_name,
    )
    if not organic:
        return candidate_urls, harvested
    logger.info(
        "[PRICE] organic PDP harvest added %d candidate(s) for %s: %s",
        len(organic), query_name,
        ", ".join(label for _l, label, _r, _w in organic),
    )
    return (
        candidate_urls + [(link, label) for link, label, _r, _w in organic],
        list(harvested) + organic,
    )


# S3 electronics-authority (prong b, piece 2) — the genuine-BH electronics
# retailers whose base PDP the combined discovery often misses (sharafdg's PDP
# ranks only as a sitelink; both are crowded out by SA/OM noise). The lazy
# backfill fires ONE dedicated per-retailer query ONLY for these when zero
# genuine PDP was harvested. Kept to the VERIFIED-genuine BHD sources (lulu/
# extra serve SA/OM wrong-locale → excluded, a per-retailer query would just be
# locale-filtered out + waste a call).
_LAZY_BACKFILL_DOMAINS = ("bahrain.sharafdg.com", "bahrain.microless.com")

# W0-4e2 (ENABLE_PRICE_PARSE_OFFLOAD only): the backfill scans the UNCAPPED search
# page in slices of _W04_SCAN_CHUNK chars (+ _W04_SCAN_OVERLAP so a match starting
# near a slice end is still whole), yielding the event loop between slices.
_W04_SCAN_CHUNK = 1_000_000
_W04_SCAN_OVERLAP = 65_536


async def _lazy_bh_pdp_backfill(
    harvested: List[Tuple[str, str, str, float]],
    full_name: str,
    category: str,
) -> List[Tuple[str, str, str, float]]:
    """Bounded per-retailer PDP backfill (prong b3 HYBRID).

    For each `_LAZY_BACKFILL_DOMAINS` retailer that has NO PDP in `harvested`,
    fire ONE `site:<domain> <full_name>` Serper query. A retailer that ranks its
    PDPs (microless) yields /product/ links directly; one that returns a SEARCH
    page (sharafdg WP) → curl the page + extract the first in-domain /product/
    link from the HTML (the PDP link is present even when the price isn't).
    Every candidate passes variant_mismatch + locale + score gates. Returns the
    NEW `(link, domain, route, weight)` tuples (possibly empty). Best-effort,
    never raises. Only fires for retailers genuinely missing — $0 otherwise.
    """
    # LAZY GATE (budget): the cascade needs only ONE genuine BH PDP to win. If
    # ANY bahrain-tier PDP was already harvested (combined query + sitelinks),
    # skip the backfill entirely — $0. Only when the cheap path reached zero
    # genuine-BH PDP do we fire the bounded per-retailer queries.
    for link, _dom, route, _w in harvested:
        if route == "registry" and _is_pdp_link(link) and not is_wrong_locale_url(link):
            return []
    missing = list(_LAZY_BACKFILL_DOMAINS)

    extra: List[Tuple[str, str, str, float]] = []
    _seen: set = set()

    def _accept(link: str, title: str, domain: str):
        if not link or link in _seen or not validate_scrape_url(link):
            return
        if not _is_pdp_link(link):
            return
        if is_wrong_locale_url(link):
            return
        if full_name and title and variant_mismatch(full_name, title):
            return
        # S3 #34 — don't even harvest an accessory PDP (Galaxy-S24-case class);
        # defense-in-depth on top of extract_jsonld_price's is_accessory check.
        if title and is_accessory(title):
            return
        weight = score_source(link, category)
        if weight >= 1.5:
            _seen.add(link)
            extra.append((link, domain, "lazy_backfill", weight))

    # S3 #34 (cascade-parallelize) — fire the per-retailer Serper queries
    # CONCURRENTLY (was a serial for-loop: sharafdg ~1.7s + microless ~1.45s
    # added ~3s to the price race, contributing to the prod 15s-cap cut). gather
    # the search_web calls, then process results in `missing` order (so `extra`
    # ordering + every _accept filter is byte-identical to the serial version —
    # only WHEN the I/O fires changes, never WHICH candidates are accepted).
    async def _bd_search(bd: str):
        try:
            return bd, await search_web(f"{full_name} site:{bd}", num_results=5)
        except Exception as e:  # noqa: BLE001 — best-effort
            logger.info(f"[PRICE] lazy backfill search failed for {bd}: {e}")
            return bd, None

    search_results = await asyncio.gather(*(_bd_search(bd) for bd in missing))
    for bd, res in search_results:
        organic = (res or {}).get("organic", []) if isinstance(res, dict) else []
        # microless-style: PDPs rank directly.
        pdp_found = False
        search_pages: List[str] = []
        for it in organic[:5]:
            link = it.get("link", "")
            if _is_pdp_link(link):
                _accept(link, it.get("title", ""), bd)
                pdp_found = True
            elif bd in (link or "").lower():
                # sharafdg-style: a search/category page on the retailer domain.
                search_pages.append(link)
        # sharafdg-style fallback: curl the search page + extract its first PDP
        # links from the HTML (the price isn't rendered, but the PDP <a> is).
        if not pdp_found and search_pages:
            for sp in search_pages[:1]:
                if is_denied_url(sp):  # D03c: no listed host here either
                    continue
                try:
                    # W0-4e: the scan needs the WHOLE search page (never capped).
                    html = await curl_fetch_html(sp, cap=False)
                except Exception:  # noqa: BLE001
                    html = None
                if not html:
                    continue
                if _price_parse_offload_enabled():
                    # W0-4e2: the page is uncapped and re holds the GIL for a
                    # whole findall (a pool thread would not free the loop), so
                    # scan it ON the loop in slices and yield after each one.
                    # A match belongs to the slice it STARTS in (dedupe); the
                    # overlap keeps one starting near a slice end whole.
                    _w04_matches = []
                    _w04_n = len(html)
                    for _w04_start in range(0, _w04_n, _W04_SCAN_CHUNK):
                        _w04_end = min(_w04_start + _W04_SCAN_CHUNK + _W04_SCAN_OVERLAP, _w04_n)
                        for _w04_m in re.finditer(r'href=["\'](https?://[^"\']*?/product/[^"\']+)["\']', html[_w04_start:_w04_end], re.IGNORECASE):
                            if _w04_start + _w04_m.start() < _w04_start + _W04_SCAN_CHUNK:
                                _w04_matches.append(_w04_m.group(1))
                        await asyncio.sleep(0)
                else:
                    _w04_matches = re.findall(r'href=["\'](https?://[^"\']*?/product/[^"\']+)["\']', html, re.IGNORECASE)
                for m in _w04_matches:
                    if bd in m.lower():
                        # title unknown from a bare href — variant-gate on the slug.
                        slug = m.rstrip("/").rsplit("/", 1)[-1].replace("-", " ")
                        _accept(m, slug, bd)

    if extra:
        logger.info(
            "[PRICE] lazy BH PDP backfill added %d candidate(s) for %r: %s",
            len(extra), full_name, [e[0][:70] for e in extra],
        )
    return extra


def _tier_fill_has_missing(brand: str, name: str, category: str, specs_so_far: dict) -> bool:
    """S78-TG (TG3/TG4, ruling Q1) -- True iff tier2/tier3 would actually run a fill
    for this product: the same subtype-filtered non-negotiable list and the same
    "missing" test the two tiers apply, and not under the D1 no-fabrication veto
    (read via the pure flag reader, never _no_fabrication_blocks_refill, which logs).
    A tier that would return {} at once is never "skipped": it is called exactly as
    at base, so no skip line and no mark is ever written for a no-op."""
    from app.services.extraction_service import (
        non_negotiable_fields_for, specs_no_fabrication_enabled,
    )
    if specs_no_fabrication_enabled():
        return False
    specs_so_far = specs_so_far or {}
    for field in non_negotiable_fields_for(category, _detect_subtype(brand, name, category)):
        value = specs_so_far.get(field)
        if not value or value in ("N/A", ""):
            return True
    return False


class StructuredComparisonService:
    """Main service for structured product comparisons.

    Orchestrates: parse -> fetch -> score -> compare -> build response.
    Delegates price/rating/review/fact-check to focused modules.
    """

    # Class-level constants preserved for backward compat (tests reference self.CONSTANT)
    ACCESSORY_KEYWORDS = ACCESSORY_KEYWORDS
    HIGH_VALUE_KEYWORDS = HIGH_VALUE_KEYWORDS
    COUNTERFEIT_KEYWORDS = COUNTERFEIT_KEYWORDS
    LUXURY_BRAND_KEYWORDS = LUXURY_BRAND_KEYWORDS
    OFFICIAL_BRAND_DOMAINS = OFFICIAL_BRAND_DOMAINS
    AUTHORIZED_LUXURY_RETAILERS = AUTHORIZED_LUXURY_RETAILERS
    GCC_LUXURY_RETAILERS = GCC_LUXURY_RETAILERS
    SUPPLEMENT_KEYWORDS = SUPPLEMENT_KEYWORDS
    MANUFACTURER_BRAND_WORDS = MANUFACTURER_BRAND_WORDS
    PHARMACY_DOMAINS = PHARMACY_DOMAINS
    CATEGORY_REVIEW_TERMS = CATEGORY_REVIEW_TERMS
    GARBAGE_PATTERNS = GARBAGE_PATTERNS
    NEGATIVE_INDICATORS = NEGATIVE_INDICATORS
    POSITIVE_INDICATORS = POSITIVE_INDICATORS
    RATING_TIER_1 = RATING_TIER_1
    RATING_TIER_2 = RATING_TIER_2
    RATING_TIER_3 = RATING_TIER_3
    CURRENCY_SYMBOLS = CURRENCY_SYMBOLS
    CURRENCY_CODES = CURRENCY_CODES
    PAGE_SCRAPE_TIMEOUT = PAGE_SCRAPE_TIMEOUT
    TIER_15_BUDGET_TIMEOUT = TIER_15_BUDGET_TIMEOUT

    def __init__(self):
        self.total_cost = 0.0
        self.api_calls = 0
        self.gpt_calls = 0
        self.serper_calls = 0
        self._shopping_items_cache = {}
        self._openai_ledger = None  # COST-METER (#66): bound at each compare entry
        # B.0 (Lane F1, F1.4) — per-request Tier 1.5 routing record, keyed by
        # full_name -> {route, source_weight}. Written when a registry/legacy
        # candidate wins the fan_out race; read by the source_trace builder so
        # each price-value trace entry records which path fired.
        self._tier15_routes: Dict[str, Dict[str, Any]] = {}
        # S3-genuine prod-hardening (Fix A) — per-request parked-price stash,
        # keyed full_name -> price dict. _get_price writes the parked converted_usd
        # (or any best-so-far) HERE the moment it parks it, BEFORE the slow render
        # wave. If the outer 15s price-race wait_for then CANCELS _get_price (the
        # render-on-global timeout), the local parked var dies with the stack
        # frame — but this survives on self, so the Phase-1 timeout handler returns
        # it instead of None. Never regress price->no-price.
        self._parked_price: Dict[str, Dict[str, Any]] = {}
        # Fragrance same-size re-selection — per-request retained price
        # candidates, keyed by full_name. _get_price's Tier-1.5 fan_out stashes
        # the completed candidates here (best + alternates) so reconcile_pair_sizes
        # can re-rank them to the pair's COMMON target size WITHOUT a new fetch
        # (the WS5-deferred candidate-retention work). Reset per request alongside
        # _parked_price.
        self._price_candidates: Dict[str, List[Dict[str, Any]]] = {}
        # WS1 (genuine-bh-latency bundle, D1) — per-request best-available
        # partial stash. `_compare_from_text_impl` writes each stage onto these
        # as it lands (product_data after Phase-1 gather, scoring_result/names/
        # tradeoffs/confidence after scoring, comparison after the verdict). When
        # the outer STREAM_HARD_CAP_SECONDS wait_for in compare_from_text CANCELS
        # the impl mid-flight, the local stage vars die with the stack frame — but
        # these survive on self, so the timeout handler can assemble a best-
        # available partial response (success:true + metadata.partial) instead of
        # returning a bare scary code:TIMEOUT error. Reset at the top of each
        # impl run (sync path; the streaming path has its own settle handler).
        self._partial_build_ctx: Optional[Dict[str, Any]] = None
        self._partial_product_data: Optional[List[Dict[str, Any]]] = None
        self._partial_scoring_result: Optional[Dict[str, Any]] = None
        self._partial_product_names: Optional[List[str]] = None
        self._partial_comparison: Optional[Dict[str, Any]] = None
        # FANOUT-STARVE D7 (FS-R4) -- the compare deadline both entries record (a
        # time.monotonic() instant, the clock of the stream deadline) and the
        # per-run "Phase 2 was skipped" mark the residual guard sets; both are
        # read only under ENABLE_PHASE2_RESIDUAL_GUARD / by the metadata stamp.
        self._compare_deadline: Optional[float] = None
        # INC-I2a (ENABLE_IMAGE_LATE_BIND): the per-request late-picture registry
        # (slot -> entry); empty with the flag OFF.
        self._late_images: Dict[int, Dict[str, Any]] = {}
        self._phase2_skipped: bool = False
        # S78-TG (TG4) -- the per-run Tier-2/3 skip marks the residual guard appends
        # ({"product": <slot>, "tier": "tier2"|"tier3"}); stamped as the additive
        # metadata.tier_fill_skipped only when non-empty (flag-ON only).
        self._tier_fill_skipped: List[Dict[str, Any]] = []
        # Session 70 OAI_OBS #268 (R2.5) — True when the SERVED verdict ran on
        # the standard model instead of the configured verdict model (the
        # router's daily-cap downgrade or the 429 fallback). Read off
        # generate_comparison's success usage dict; reset per run; surfaced as
        # the additive, absent-unless-true metadata.model_downgraded.
        self._verdict_model_downgraded: bool = False
        # Launch degradation fix (2026-07-06) — the EARLY identity+specs buffer.
        # Holds each product's `result` dict BY REFERENCE the instant
        # _fetch_product_data builds it (indexed by product position 0/1), so a
        # hard-cap cancel that fires DURING the Phase-1 gather (before
        # _partial_product_data is set at the post-gather stash) still exposes the
        # landed identity + specs. `_partial_has_usable_data`/`_build_partial_response`
        # fall back to this buffer when the post-gather stash is still None. Reset
        # per-request on BOTH the sync and streaming paths; only populated when
        # _early_specs_stash_enabled() (default ON) — empty ⇒ byte-identical.
        self._early_specs_buffer: Optional[List[Optional[Dict[str, Any]]]] = None
        # S78-F8 (D3) -- per-run Phase-1 DATA-race outcomes, slot -> {race key ->
        # "timeout" | "error" | "ok"}, written under ENABLE_ALL_TIMEOUT_CAP_AS_TIMEOUT
        # only (eager done-callbacks on specs/price + the post-loop block), read only
        # by the REST hard-cap handler's INSUFFICIENT_DATA branch under the same flag.
        # Reset per run at both entries.
        self._phase1_race_outcomes: Dict[int, Dict[str, str]] = {}

    # ============================================
    # Static method wrappers for backward compat
    # (tests call svc._is_luxury_brand() etc.)
    # ============================================

    @staticmethod
    def _is_counterfeit_listing(title: str) -> bool:
        return is_counterfeit_listing(title)

    @staticmethod
    def _is_accessory(title: str) -> bool:
        return is_accessory(title)

    @staticmethod
    def _is_high_value_query(product_name: str) -> bool:
        return is_high_value_query(product_name)

    @staticmethod
    def _is_luxury_brand(product_name: str) -> bool:
        return is_luxury_brand(product_name)

    @staticmethod
    def _is_supplement_query(product_name: str) -> bool:
        return is_supplement_query(product_name)

    @staticmethod
    def _validate_price_query(brand: str, name: str, region: str) -> bool:
        return validate_price_query(brand, name, region)

    @staticmethod
    def _validate_scrape_url(url: str) -> bool:
        return validate_scrape_url(url)

    @staticmethod
    def _extract_domain(url: str) -> str:
        return extract_domain(url)

    @staticmethod
    def _parse_price_string(price_str: str) -> Optional[float]:
        return parse_price_string(price_str)

    @staticmethod
    def _detect_currency(price_str: str) -> Optional[str]:
        return detect_currency(price_str)

    @staticmethod
    def _normalize_words(text: str) -> set:
        return normalize_words(text)

    @staticmethod
    def _numbers_match(product_name: str, title: str) -> bool:
        return numbers_match(product_name, title)

    @staticmethod
    def _strict_title_match(product_name: str, title: str) -> bool:
        return strict_title_match(product_name, title)

    @staticmethod
    def _get_retailer_score(retailer_name: str) -> float:
        return get_retailer_score(retailer_name)

    @staticmethod
    def _sanitize_gpt_price(price: Optional[Dict]) -> None:
        sanitize_gpt_price(price)

    @staticmethod
    def _convert_gpt_price_currency(price: Optional[Dict], target_currency: str) -> None:
        _convert_gpt_price_currency(price, target_currency)

    @staticmethod
    def _extract_jsonld_price(html: str, brand: str, expected_currency: str) -> Optional[Dict[str, Any]]:
        return extract_jsonld_price(html, brand, expected_currency)

    @staticmethod
    def _get_rating_tier(source: str) -> int:
        return get_rating_tier(source)

    @staticmethod
    def _clean_specs(specs: Dict[str, Any]) -> Dict[str, Any]:
        """Clean specs for display; lift _source markers into _field_confidence."""
        if not specs or not isinstance(specs, dict):
            return {}
        meta_keys = {"brand", "model", "variant", "category", "_cached", "error"}

        # Lift _source siblings into a confidence map: snippet_N -> 'snippet',
        # 'training' -> 'training_data'. Used by UI to subtly indicate which
        # specs came from live search vs general product knowledge.
        field_confidence: Dict[str, str] = {}
        for key, value in specs.items():
            if not key.endswith("_source"):
                continue
            base_key = key[: -len("_source")]
            if not isinstance(value, str):
                continue
            if value.startswith("snippet"):
                field_confidence[base_key] = "snippet"
            elif value == "training":
                field_confidence[base_key] = "training_data"
            else:
                field_confidence[base_key] = value

        cleaned = {}
        for key, value in specs.items():
            if key in meta_keys:
                continue
            if key.endswith("_source"):
                continue
            if key.startswith("_"):
                continue
            if value is None or value == "" or value == "null" or (isinstance(value, str) and "or null" in value.lower()):
                cleaned[key] = "N/A"
            elif isinstance(value, list):
                cleaned[key] = ", ".join(str(v) for v in value)
            elif isinstance(value, dict):
                cleaned[key] = json.dumps(value)
            else:
                cleaned[key] = str(value) if not isinstance(value, str) else value

        if field_confidence:
            cleaned["_field_confidence"] = field_confidence
        # Issue #107 (flag ON) — carry the persisted citation-confidence map
        # through the display-clean, next to _field_confidence. Without this
        # the enriched re-cache (which reads the CLEANED dict) would overwrite
        # a good cache entry with one missing the key, silently re-killing the
        # citation layer for that product. Carried through from the input,
        # never recomputed. Flag OFF: stripped exactly as today.
        if spec_confidence_cache_enabled():
            _citation_map = specs.get("_spec_citation_confidence")
            if isinstance(_citation_map, dict) and _citation_map:
                cleaned["_spec_citation_confidence"] = _citation_map
        return cleaned

    def _has_retailer_url(self, source: str) -> bool:
        return has_retailer_url(source)

    def _build_retailer_url(self, source: str, product_name: str) -> Optional[str]:
        return build_retailer_url(source, product_name)

    def _get_official_domain(self, product_name: str) -> Optional[str]:
        return get_official_domain(product_name)

    def _derive_rating_from_scores(self, overall_score: float) -> float:
        return derive_rating_from_scores(overall_score)

    # Delegated methods
    def _clean_review_content(self, reviews: dict) -> dict:
        return clean_review_content(reviews)

    def _clean_review_citations(self, reviews: dict, search_results: list) -> dict:
        return clean_review_citations(reviews, search_results)

    def _verify_spec_citations(self, specs: Dict, search_snippets: List[str]) -> Dict[str, str]:
        return verify_spec_citations(specs, search_snippets)

    def _cross_validate_specs_with_shopping(
        self, specs: Dict, shopping_items: List[Dict], product_name: str = ""
    ) -> Dict[str, str]:
        # #108 — product_name feeds the flag-ON identity fence (a model-number
        # digit cannot upgrade a spec value); optional so existing callers and
        # tests stay valid, ignored when ENABLE_CITATION_RUBRIC_V2 is off.
        return cross_validate_specs_with_shopping(specs, shopping_items, product_name)

    def _verify_review_sentiment(self, reviews: Dict, source_ratings: List[Dict]) -> Dict:
        return verify_review_sentiment(reviews, source_ratings)

    def _verify_price(self, price: Dict, shopping_items: List[Dict]) -> Dict:
        return verify_price(price, shopping_items)

    def _build_fact_check(self, product: Dict) -> Dict:
        return build_fact_check(product)

    def _extract_price_from_shopping(self, product_name: str, shopping_items: List[Dict], currency: str, shopping_region: Optional[str] = None) -> Optional[Dict[str, Any]]:
        return extract_price_from_shopping(product_name, shopping_items, currency, shopping_region=shopping_region)

    def _extract_price_from_html(self, html: str, product_name: str, currency: str, domain: str, url: str) -> Optional[Dict[str, Any]]:
        return extract_price_from_html(html, product_name, currency, domain, url)

    # ------------------------------------------------------------------
    # WS-G G3 — per-attempt provider trace (backend observability ONLY).
    # ------------------------------------------------------------------
    def _init_provider_attempts(self) -> None:
        """Bind a fresh request-scoped provider-attempt collector. Mirrors the
        `self._source_trace = {}` init at the top of compare_from_text(_streaming):
        the canonical list lives on `self._provider_attempts` AND is published on
        the module ContextVar so the module-level render scrapers (no `self`) append
        into the SAME list. Always-on, $0, metadata-only."""
        self._provider_attempts: List[Dict[str, Any]] = []
        _PROVIDER_ATTEMPTS_CTX.set(self._provider_attempts)
        # D14: the robots-skip / outcome aggregator (flag OFF: one env read).
        live_robots.bind_attempts()
        # INC-SH1: the per-compare set of ended hosts of the named live read (OFF:
        # one env read).
        bind_shopify_named_read_scope()
        # INC-SH403: the per-compare scope of the host stop's skip line (OFF: one env read).
        _ps_mod.host_stop.bind_scope()

    def _attach_provider_attempts(self, source_trace: Dict[str, Any]) -> Dict[str, Any]:
        """Attach the collected provider attempts under the EXISTING
        source_trace at `races["price"]["attempts"]` (no new top-level key). The
        per-product `_source_trace` shape carries per-product races; the
        request-level provider attempts attach onto a single price race so a
        reader finds them where they look for price observability. Strictly
        additive — does nothing when no attempts were recorded; never raises; the
        FE renders neither source_trace nor attempts."""
        try:
            attempts = getattr(self, "_provider_attempts", None)
            if not attempts or not isinstance(source_trace, dict):
                return source_trace
            races = source_trace.setdefault("races", {})
            if not isinstance(races, dict):
                return source_trace
            price_race = races.setdefault("price", {})
            if isinstance(price_race, dict):
                price_race["attempts"] = attempts
        except Exception as e:  # noqa: BLE001 — observability must never break a response
            logger.warning("[G3] attach_provider_attempts failed: %s", e)
        return source_trace

    def _extract_rating_from_shopping(self, product_name: str, shopping_items: List[Dict]) -> Dict[str, Any]:
        return extract_rating_from_shopping(product_name, shopping_items)

    def _collect_retailer_ratings(self, full_name: str) -> List[Dict[str, Any]]:
        return collect_retailer_ratings(full_name, self._shopping_items_cache)

    async def _fetch_page_price(self, url: str, product_name: str, currency: str = "BHD") -> Optional[Dict[str, Any]]:
        """Fetch a product page via curl_cffi and extract price from structured data.
        Kept as instance method so tests can patch _curl_fetch_html via patch.object."""
        if not ENABLE_PAGE_SCRAPE:
            return None
        domain = urlparse(url).netloc.replace("www.", "")
        html = await self._curl_fetch_html(url)
        if html:
            # R-W04 (W0-4c) — routed through the shared helper: flag OFF it is the
            # same inline call; flag ON the parse runs on the price-parse pool.
            price = await _extract_price_from_html_maybe_offloaded(
                html, product_name, currency, domain, url,
            )
            if price:
                return price
            return {"_got_html": True}
        return None

    async def _curl_fetch_html(self, url: str) -> Optional[str]:
        return await curl_fetch_html(url)

    async def _fetch_iherb_price(self, query: str, brand: str, full_name: str, region_code: str, currency: str) -> Optional[Dict[str, Any]]:
        return await fetch_iherb_price(query, brand, full_name, region_code, currency)

    async def _fetch_pharmacy_price(self, serper_organic: List[Dict], brand: str, full_name: str, currency: str) -> Optional[Dict[str, Any]]:
        return await fetch_pharmacy_price(serper_organic, brand, full_name, currency, track_serper_cost_fn=self._track_serper_cost)

    async def _try_pharmacy_urls(self, pharmacy_urls: List[Tuple[str, str]], brand: str, currency: str) -> Optional[Dict[str, Any]]:
        from app.services.price_service import _try_pharmacy_urls
        return await _try_pharmacy_urls(pharmacy_urls, brand, currency)

    # ============================================
    # Main entry points
    # ============================================

    def _early_specs_buffer_list(self) -> List[Dict[str, Any]]:
        """Launch degradation fix (2026-07-06) — the compacted early buffer: the
        per-product `result` dicts registered by _fetch_product_data, dropping any
        slot never filled (None). Empty when the buffer was never populated (flag
        OFF or no _fetch_product_data ran), so it is a safe FALLBACK source that
        the partial paths consult only when the post-gather stash is still None."""
        return [pd for pd in (self._early_specs_buffer or []) if isinstance(pd, dict)]

    def _partial_has_usable_data(self) -> bool:
        """WS1 (D1) — True when at least one product has usable Phase-1 data
        (specs OR a price) stashed. Mirrors the inverse of
        `_phase1_completely_failed`: a product is usable if EITHER specs or
        price landed. When neither product has anything, the timeout handler
        falls through to the existing INSUFFICIENT_DATA error instead of
        shipping an empty 'partial'.

        Launch degradation fix (2026-07-06) — falls back to the EARLY buffer
        (identity+specs stashed the instant each product started) when the
        post-gather stash (_partial_product_data, set only AFTER the pair gather
        completes) is still None — i.e. a cancel DURING the gather."""
        pd_list = self._partial_product_data or self._early_specs_buffer_list()
        if not pd_list:
            return False
        for pd in pd_list:
            if not isinstance(pd, dict):
                continue
            if pd.get("specs") is not None or pd.get("price") is not None:
                return True
        return False

    def _cap_all_data_races_timed_out(self) -> bool:
        """S78-F8 (D4, rulings R2/R3) -- ENABLE_ALL_TIMEOUT_CAP_AS_TIMEOUT (default
        OFF, read per call): True when every product the early buffer registered
        holds no usable data and none of its Phase-1 DATA races (specs, price)
        completed or raised: a recorded data race must be "timeout"; an absent one
        was cut by the cap or never started. reviews / image_url never count.
        Fail-closed: any missing or contrary evidence -> False (the base
        INSUFFICIENT_DATA body). Flag OFF: returns False before any state is read."""
        if not _flag_on("ENABLE_ALL_TIMEOUT_CAP_AS_TIMEOUT"):
            return False
        buffer = getattr(self, "_early_specs_buffer", None)
        if not isinstance(buffer, list):
            return False
        outcomes = getattr(self, "_phase1_race_outcomes", None)
        if not isinstance(outcomes, dict):
            outcomes = {}
        populated = 0
        for slot, pd in enumerate(buffer):  # the slot index, never the compacted list
            if not isinstance(pd, dict):
                continue
            populated += 1
            if pd.get("specs") is not None or pd.get("price") is not None:
                return False  # R3 (spec 7.2): usable data present, any arm
            rec = outcomes.get(slot)
            if not isinstance(rec, dict):
                # no record (a mid-request flip): a landed key is a completed race
                if "specs" in pd or "price" in pd:
                    return False
                continue  # identities only, nothing recorded: cut by the cap
            for key in ("specs", "price"):
                if key in rec and rec[key] != "timeout":
                    return False  # a completed ("ok") or raised ("error") data race
        return populated > 0

    def _cap_timeout_log_counts(self) -> Tuple[int, int, int]:
        """S78-F8 (D5, ruling R7): (products, data races recorded, timed out) for
        the one WARNING line; called only after _cap_all_data_races_timed_out()
        returned True. Pure."""
        buffer = getattr(self, "_early_specs_buffer", None)
        outcomes = getattr(self, "_phase1_race_outcomes", None)
        if not isinstance(outcomes, dict):
            outcomes = {}
        products = recorded = timed_out = 0
        for slot, pd in enumerate(buffer if isinstance(buffer, list) else []):
            if not isinstance(pd, dict):
                continue
            products += 1
            rec = outcomes.get(slot)
            if isinstance(rec, dict):
                for key in ("specs", "price"):
                    if key in rec:
                        recorded += 1
                        if rec[key] == "timeout":
                            timed_out += 1
        return products, recorded, timed_out

    def _record_phase1_race(self, slot: int, key: str, task: Any) -> None:
        """S78-F8 (ruling R2) -- the eager done-callback on the specs / price race
        task, attached only under the hoisted flag read: a task cancelled by the
        hard cap records NOTHING (cut, not completed); otherwise "timeout" /
        "error" / "ok" by its exception. Never raises."""
        try:
            if task.cancelled():
                return
            exc = task.exception()
            if isinstance(exc, asyncio.TimeoutError):
                outcome = "timeout"
            elif exc is not None:
                outcome = "error"
            else:
                outcome = "ok"
            outcomes = getattr(self, "_phase1_race_outcomes", None)
            if not isinstance(outcomes, dict):
                outcomes = {}
                self._phase1_race_outcomes = outcomes
            outcomes.setdefault(slot, {})[key] = outcome
        except Exception:  # noqa: BLE001
            pass

    def _partial_stage(self) -> str:
        """W4-4 — the stage the partial CARRIED, derived from the same stash
        `_build_partial_response` reads: `verdict` (verdict stashed), `scoring`
        (scoring stashed, no verdict), `post_gather` (product data, no scoring),
        `gather` (early buffer only). Never `none`: every call site gates on
        `_partial_has_usable_data`. The streaming path never stashes, so a
        streaming partial reports the early-buffer value even after later stages
        ran (latent while phones use REST; recorded follow-up)."""
        if self._partial_comparison:
            return "verdict"
        if self._partial_scoring_result:
            return "scoring"
        if self._partial_product_data:
            return "post_gather"
        return "gather"

    def _build_partial_response(self, *, elapsed_seconds: float) -> Dict[str, Any]:
        """WS1 (D1) — assemble a best-available response from whatever stages
        landed before the hard cap fired. Reuses `build_comparison_response`
        (which already defaults every missing kwarg) so the partial body has
        the SAME shape as a full response — the FE renders it normally. Marks
        `metadata.partial=true` so the FE can show a subtle 'still settling'
        affordance.

        Stage availability cascade:
          - product_data: required (caller checks `_partial_has_usable_data`).
          - scoring_result: real dimension scores + deterministic winner if
            scoring finished; else {} → build_comparison_response falls back to
            the GPT winner (0) and MISSING_SCORE dims.
          - comparison (verdict): real winner_declaration/reason if the GPT
            verdict finished; else {} → build_comparison_response renders the
            templated factual_verdict + product-name winner with no scary copy.

        Never raises — any failure falls through to the caller's INSUFFICIENT_
        DATA path via the try/except in `compare_from_text`.
        """
        ctx = self._partial_build_ctx or {}
        # Launch degradation fix (2026-07-06) — fall back to the EARLY buffer when
        # the post-gather stash is still None (cancel DURING the Phase-1 gather).
        product_data = self._partial_product_data or self._early_specs_buffer_list() or []
        # S81-07m: while the text check acts, the review text is in the result once it is clear.
        if _llm_router.decide("moderation") == "anthropic" and not ctx.get("reviews_clear"):
            from app.services.content_safety_service import without_review_text
            product_data = [without_review_text(p) for p in product_data]
        scoring_result = self._partial_scoring_result or {}
        partial_stage = self._partial_stage()
        # W4-4 R1(i) — flag ON, post-gather stash present and scoring absent:
        # compute the deterministic scores on the stash (pure CPU, no LLM, no
        # network) instead of shipping a fabricated 70/69 crowned by input
        # order. ctx user_preferences only (no behavior/cohort profile). A
        # compute failure leaves {} so the builder ships the honest null shape.
        if not scoring_result and self._partial_product_data and _honest_partial_scoring_enabled():
            try:
                scoring_result = get_scoring_service().compute_scores(
                    product_data, preferences=ctx.get("user_preferences"),
                ) or {}
            except Exception as e:  # noqa: BLE001 — partial must never crash
                logger.warning("[W4-4] partial compute_scores failed: %s", type(e).__name__)
                scoring_result = {}
        comparison = self._partial_comparison or {}
        product_names = self._partial_product_names or [
            p.get("name", "") for p in product_data
        ]

        # Derive tradeoffs + confidence ONLY when scoring landed; otherwise the
        # response carries empty tradeoffs + a low-signal confidence default
        # (build_comparison_response tolerates both).
        tradeoffs: List[Dict[str, Any]] = []
        confidence: Dict[str, Any] = {}
        try:
            scoring_service = get_scoring_service()
            if scoring_result:
                tradeoffs = scoring_service.compute_tradeoff_pairs(
                    scoring_result.get("dimension_winners", {}),
                    product_names,
                    scoring_result.get("winner_index", 0),
                    # F4.2 — pass scores so a winner-sweep falls back to the
                    # loser's strongest dim (non-empty runner-up card).
                    scores=scoring_result.get("scores"),
                )
            confidence = scoring_service.compute_confidence(
                product_data,
                shopping_count=len(self._shopping_items_cache),
                cached=ctx.get("from_cache", False),
            )
        except Exception as e:  # noqa: BLE001 — partial must never crash
            logger.warning("[WS1] partial tradeoff/confidence derive failed: %s", e)

        # F4.4 — on the hard-cap partial path the LLM verdict may be empty
        # (comparison == {}), leaving the user with no recommendation at all.
        # When scoring landed, synthesize a DETERMINISTIC verdict from the scores
        # so the user always gets SOMETHING (winner + a score-based reason +
        # the loser's strongest dim as the tradeoff). Never overwrites a real LLM
        # verdict — only fills when winner_reason/declaration are missing.
        if scoring_result and not (comparison.get("winner_reason") and comparison.get("winner_declaration")):
            try:
                comparison = self._deterministic_partial_verdict(
                    comparison, scoring_result, product_names, tradeoffs
                )
            except Exception as e:  # noqa: BLE001 — partial must never crash
                logger.warning("[WS1] deterministic partial verdict failed: %s", e)

        result = build_comparison_response(
            product_data=product_data,
            comparison=comparison,
            scoring_result=scoring_result,
            product_names=product_names,
            tradeoffs=tradeoffs,
            confidence=confidence,
            user_preferences=ctx.get("user_preferences"),
            from_cache=ctx.get("from_cache", False),
            query=ctx.get("query", ""),
            region=ctx.get("region", "bahrain"),
            category_used=ctx.get("category_used", ""),
            category_switched=ctx.get("category_switched", False),
            original_category=ctx.get("original_category"),
            total_cost=self.total_cost,
            api_calls=self.api_calls,
            gpt_calls=self.gpt_calls,
            serper_calls=self.serper_calls,
            elapsed_seconds=elapsed_seconds,
            # F1 (F3) — surface the RESOLVED pair category on metadata too. The
            # builder writes category_used only at the top level, not into the
            # metadata block, so partial fragrance responses were shipping
            # `metadata.category_used = None` despite products[i]["category"] and
            # top-level category_used being correctly resolved by
            # _resolve_pair_category (folded into ctx at the resolution site).
            # Mirror the same ctx value the positional kwarg above uses so the
            # two never diverge; an unresolved (mid-resolution timeout) ctx
            # carries "" — never None, never a phantom category.
            metadata={
                "partial": True,
                # W4-4 (unflagged, additive) — gather/post_gather/scoring/verdict.
                "partial_stage": partial_stage,
                "category_used": ctx.get("category_used", ""),
            },
            # Phase 3.1 — cohort proof line on the partial path too. ctx carries
            # demographics_profile only if the await landed before the hard cap;
            # absent → None → key omitted (badge hides). Same chokepoint, same gate.
            cohort_summary=self._build_cohort_summary(ctx.get("demographics_profile")),
            # COST-METER (#66): the calls recorded before the hard cap fired.
            openai_usage=summarize_openai_ledger(self._openai_ledger),
            # B1 (S80): the per-product categories (None before the pair resolution).
            product_categories=ctx.get("product_categories"),
            kb_views=getattr(self, "_kb_views", None),  # S81-11b
            output_lang=ctx.get("output_lang"),  # S81-18b
        )
        # M18 PO-fact-check-10 — Decision 7 notice (additive metadata key).
        result = attach_data_freshness_notice(result)
        self._stamp_unit_metadata(result)
        return result

    def _kb_ingest_tail(
        self,
        result: Dict[str, Any],
        product_data: Any,
        *,
        product_categories: Any,
        region: Any,
        vision: bool,
        marks: Any = None,
    ) -> None:
        """S81-17 KB-INGEST + D05 FIELD-STATUS, called at the two success exits
        only (REST after the L3 moderation pass, before `return result`; stream
        after it, before the `settle_complete` yield). Both flags are read FIRST;
        both OFF -> return (no projection, no task, no key). Otherwise the plain-data
        projection is built on the loop with no I/O (a failure is one WARNING and the
        body untouched); ENABLE_FIELD_STATUS_METADATA stamps the additive
        `metadata.field_status`; ENABLE_KB_INGEST hands kb_ingest.run_job to ONE
        asyncio.to_thread inside ONE fire-and-forget task (label `kb_ingest`),
        never awaited: the response never waits for, or sees, the job. INC-P4a B1
        (ruling ORCH-P4A-E): ``marks`` are the cache marks the exit read before the
        build (kb_ingest.cache_marks); they reach the projected price only."""
        ingest = kb_ingest.kb_ingest_enabled()
        expose = kb_ingest.field_status_metadata_enabled()
        if not (ingest or expose):
            return
        try:
            snap = kb_ingest.build_job(
                result, product_data, product_categories=product_categories,
                region=region, vision=vision, captured_at=kb_ingest._now(), marks=marks,
            )
        except Exception as exc:  # noqa: BLE001 - the response never depends on it
            logger.warning("[KB_INGEST] build failed: %s", type(exc).__name__)
            return
        if expose:
            metadata = result.setdefault("metadata", {})
            if isinstance(metadata, dict):
                metadata["field_status"] = snap["field_status"]
        if ingest:
            _fire_and_forget(asyncio.to_thread(kb_ingest.run_job, snap), "kb_ingest")

    def _stamp_unit_metadata(self, response: Dict[str, Any]) -> None:
        """FANOUT-STARVE (FS-R3 m9 / FS-R4) -- the additive, flag-ON-only metadata keys
        `parse_presplit` / `parse_fallback` (the Step-1 marks `_parse_with_budget` left
        in the partial build ctx) and `phase2_skipped` (set by the residual guard).
        Written post-build on all three paths: the REST success body, the partial
        builder and the stream complete payload (each call site node-proven; the
        success paths by tests/test_s75_fanout_identity.py, FY5 / FY25). With every
        flag OFF no mark exists and no key is written (byte-identical)."""
        metadata = response.get("metadata")
        if not isinstance(metadata, dict):
            return
        ctx = self._partial_build_ctx or {}
        for key in ("parse_presplit", "parse_fallback"):
            if ctx.get(key) is True:
                metadata[key] = True
        if self._phase2_skipped:
            metadata["phase2_skipped"] = True
        # S78-TG (TG4) -- a sorted COPY of the Tier-2/3 skip marks, only when a skip
        # happened under the flag; the flag is not re-read here (ruling Q4).
        marks = getattr(self, "_tier_fill_skipped", None)
        if marks:
            metadata["tier_fill_skipped"] = sorted(
                (dict(m) for m in marks),
                key=lambda m: (m.get("product", 0), m.get("tier", "")),
            )
        # S81-18 H7: the per-slot KB hit marks, only when the flag started the
        # card task for this compare (additive; absent with the flag OFF).
        kb_marks = getattr(self, "_kb_hit_marks", None)
        if kb_marks:
            metadata["kb_hit"] = list(kb_marks)
            # S81-22c: the KB card product id of each slot that served a full or
            # partial card (null otherwise), an additive sibling of kb_hit; absent
            # when no slot holds one, so a both-miss compare stays byte-identical.
            views = (list(getattr(self, "_kb_views", None) or []) + [None, None])[:2]
            kb_ids = [v["pid"] if isinstance(v, dict) and v.get("hit") in ("full", "partial")
                      and isinstance(v.get("pid"), str) and v["pid"] else None for v in views]
            if any(kb_ids):
                metadata["kb_product_ids"] = kb_ids

    def _tier_fill_residual_skip(
        self, tier: str, wall_seconds: float, *, brand: str, name: str,
        category: str, specs_so_far: dict, partial_slot: Optional[int],
    ) -> bool:
        """S78-TG (TG1-TG4) -- ENABLE_TIER_FILL_RESIDUAL_GUARD (default OFF, read per
        call): True when the tier must NOT run because the compare deadline is closer
        than its wall + TAIL_RESERVE_SECONDS and the tier has a field to fill. No
        deadline (None / missing) -> never skip. One INFO line + one mark per skip.
        Flag OFF: returns False before the deadline, the clock or the knob is read."""
        if not _flag_on("ENABLE_TIER_FILL_RESIDUAL_GUARD"):
            return False
        deadline = getattr(self, "_compare_deadline", None)
        if deadline is None:
            return False
        residual = deadline - time.monotonic()
        if not _tier_fill_residual_short(residual, wall_seconds):
            return False
        if not _tier_fill_has_missing(brand, name, category, specs_so_far):
            return False
        product = partial_slot if partial_slot is not None else 0
        marks = getattr(self, "_tier_fill_skipped", None)
        if not isinstance(marks, list):
            marks = []
            self._tier_fill_skipped = marks
        marks.append({"product": product, "tier": tier})
        logger.info("[L2.6] %s skipped residual=%.1fs product=%d", tier, residual, product)
        return True

    async def _parse_with_budget(self, query: str) -> Tuple[Dict[str, Any], Dict[str, int]]:
        """FANOUT-STARVE D8 (FS-R3, FG-4) -- the ONE Step-1 seam both compare entries
        call in place of the bare `parse_product_query(query)`.

        (i) ENABLE_PARSE_PRESPLIT (default OFF): a query that splits on its FIRST
        case-insensitive " vs " into two clean halves takes the explicit-pair shape
        the app already sends (brand "", sanitized name, keyword category) with NO LLM
        call; `parsed["_parse_presplit"]` is True. No clean split -> the LLM parse.
        (ii) ENABLE_PARSE_BUDGET (default OFF), a STALL guard: the LLM parse runs under
        asyncio.wait_for(PARSE_TIMEOUT_SECONDS, default 8.0); on timeout the same
        deterministic split (`parsed["_parse_fallback"]` True), or, with no clean
        split, a products-less dict so the caller ships today's parse-failure body.
        Both OFF: the bare await, byte-identical, and the knob is never read.

        Returns (parsed, usage) exactly like parse_product_query; usage is {} on the
        presplit / fallback paths (no LLM ran, so the caller tracks no cost, n5).
        Stated limit (FG-10): both paths trade the LLM identity (brand, variant,
        the full-context category) for the app shape under the flag. One INFO
        `[STAGE] parse done elapsed_ms=<int> mode=llm|presplit|fallback` in every
        state (logging only; never the query text)."""
        started = time.monotonic()
        mode = "llm"
        usage: Dict[str, int] = {}
        halves = _split_on_vs(query) if _flag_on("ENABLE_PARSE_PRESPLIT") else None
        if halves is not None:
            parsed: Dict[str, Any] = {
                "products": _explicit_pair_products(halves),
                "comparison_type": "value", "_parse_presplit": True,
            }
            mode = "presplit"
        elif _flag_on("ENABLE_PARSE_BUDGET"):
            try:
                parsed, usage = await asyncio.wait_for(
                    parse_product_query(query), timeout=_parse_timeout_seconds(),
                )
                parsed = _strip_parse_marks(parsed)  # FY3: the marks are the seam's own
            except asyncio.TimeoutError:
                usage = {}
                fallback = _split_on_vs(query)
                if fallback is not None:
                    parsed = {
                        "products": _explicit_pair_products(fallback),
                        "comparison_type": "value", "_parse_fallback": True,
                    }
                else:
                    parsed = {"products": [], "_parse_fallback": True}
                mode = "fallback"
        else:
            parsed, usage = await parse_product_query(query)
            parsed = _strip_parse_marks(parsed)  # FY3: the marks are the seam's own
        logger.info(
            "[STAGE] parse done elapsed_ms=%d mode=%s",
            int((time.monotonic() - started) * 1000), mode,
        )
        return parsed, usage

    def _llm_unavailable_envelope(self) -> Dict[str, Any]:
        """W1-3 — the ONE body both compare entries return when the `openai`
        breaker short-circuits, so the SSE path and the POST path cannot drift.

        Shape: the existing failure envelope this route already emits (the same
        keys as the TIMEOUT / STREAM_TIMEOUT bodies built a few lines above), so
        the client's existing `parseApiError` handling applies unchanged. The
        `code` is new — text_routes maps it to 503 alongside TIMEOUT — and the
        client has no i18n key for it yet, so it renders `error` verbatim; that
        is why the copy is written to the Build-Principle-#4 contract (no
        "couldn't", no "try again", no "Failed to")."""
        return {
            "success": False,
            "error": LLM_UNAVAILABLE_FRIENDLY_MESSAGE,
            "code": "LLM_UNAVAILABLE",
            "elapsed_seconds": 0.0,
            "total_cost": self.total_cost,
            "api_calls": self.api_calls,
        }

    def _start_text_check(self, product_data: List[Dict[str, Any]]) -> Optional["asyncio.Task[None]"]:
        """S81-07m: starts the check of the review text, beside the verdict call; its answer is `reviews_clear`
        in the run's build context. None, and nothing is started, unless the moderation role decides anthropic."""
        if _llm_router.decide("moderation") != "anthropic":
            return None
        from app.services.content_safety_service import get_content_safety_service, review_text
        from app.utils.async_utils import fire_and_forget
        ctx = self._partial_build_ctx

        async def _check() -> None:
            await asyncio.sleep(0.25)  # the verdict call is sent first
            out = await get_content_safety_service().check_text(review_text(product_data))
            ctx["reviews_clear"] = out.allowed
            if not out.allowed:
                logger.info("[TEXT_CHECK] reviews left out reason=%s", "flagged" if out.answered else out.reason)

        return fire_and_forget(_check(), "text_check.reviews")

    async def _finish_text_check(
        self, reviews_check: "asyncio.Task[None]", comparison: Dict[str, Any], product_data: List[Dict[str, Any]],
        product_names: List[str], winner_index: int, query: str, end: Optional[float],
    ) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
        """S81-07m: checks the write-up (a failed verdict has none), then waits for `reviews_check`; both end by
        `end` (a monotonic instant, None: their own limits). Returns (verdict, None), or (verdict, refusal) for a
        flagged write-up. Without an answer the verdict is the failed one with the scorer's winner. The products
        keep their review text only when its check has cleared it."""
        from app.services.audit_service import log_content_blocked
        from app.services.content_safety_service import (
            SafetyResult, get_content_safety_service, without_review_text, write_up_text,
        )
        out = SafetyResult(allowed=True)
        if comparison != {"winner_index": 0, "error": COMPARISON_GENERATION_ERROR}:
            out = await get_content_safety_service().check_text(
                write_up_text(comparison, product_names), None if end is None else end - time.monotonic(),
            )
        if out.answered and not out.allowed:
            logger.info("[TEXT_CHECK] write-up flagged")
            self._late_image_drain_now()
            _fire_and_forget(
                log_content_blocked(
                    layer="moderation_api",
                    query_hash=hashlib.sha256(query.encode("utf-8")).hexdigest(),
                ),
                "log_content_blocked(moderation_api)",
            )
            return comparison, {
                "success": False,
                "error": "We don't compare this category",
                "code": "CONTENT_UNAVAILABLE",
                "layer": "moderation_api",
            }
        await asyncio.wait([reviews_check], timeout=None if end is None else max(0.0, end - time.monotonic()))
        if not (self._partial_build_ctx or {}).get("reviews_clear"):
            for product in product_data:
                product.update(without_review_text(product))
        if out.allowed:
            return comparison, None
        logger.info("[TEXT_CHECK] no answer reason=%s", out.reason)
        return {"winner_index": winner_index, "error": COMPARISON_GENERATION_ERROR}, None

    async def _resolve_explicit_pair(self, products, selected_category, start_time):
        """INC-R1 RESOLVE-OR-ASK: the body of the explicit-pair hook both entries share (each
        caller reads ENABLE_PRODUCT_RESOLVER FIRST). Resolves the two typed names once,
        tracks the model call's usage, and returns (refusal, both_resolved): the ask refusal
        dict or None, and True only when both Step-1 dicts were rewritten (the pair category
        then takes the parser path, R1-8). Total (C-7): an exception in the rewrite or in the
        refusal builder restores the base Step-1 dicts and logs ONE WARNING by type only."""
        base = [dict(_p) for _p in products]
        try:
            resolution = await _product_resolver.resolve_pair(
                [_p["name"] for _p in products], selected_category=selected_category,
            )
            if resolution.usage:
                self._track_gpt_cost(resolution.usage)
            if resolution.outcome == _product_resolver.OUTCOME_ASK:
                refusal = _product_resolver.refusal_result(
                    resolution,
                    elapsed_seconds=(datetime.now() - start_time).total_seconds(),
                    total_cost=self.total_cost,
                    api_calls=self.api_calls,
                )
                return refusal, False
            _both = _product_resolver.apply_resolution(products, resolution) is True
            typed_text.note_typed_houses(products, resolution)  # LOG-RED-2
            # INC-I2b (I-8): a rewritten dict keeps the typed name for the words guard
            # (its typed concentration); W OFF (or the guard OFF): no key.
            if _image_relevance.guard_enabled() and _image_relevance.guard_words_enabled():
                for _p, _b in zip(products, base):
                    if _p != _b:
                        _p["_typed_name"] = _b.get("name")
            return None, _both
        except Exception as exc:  # noqa: BLE001 -- the hook never raises into the compare (C-7)
            for _p, _b in zip(products, base):
                _p.clear()
                _p.update(_b)
            logger.warning(
                "[RESOLVE] hook fell back to the typed names class=%s", type(exc).__name__
            )
            return None, False

    async def compare_from_text(
        self,
        query: str,
        region: str = "bahrain",
        include_specs: bool = True,
        include_reviews: bool = True,
        include_pros_cons: bool = True,
        nocache: bool = False,
        selected_category: Optional[str] = None,
        vision_products: Optional[List[Dict]] = None,
        user_preferences: Optional[Dict[str, Any]] = None,
        user_id: Optional[str] = None,
        explicit_pair: Optional[Tuple[str, str]] = None,
        output_lang: Optional[str] = None,
        fragrance_gate: Optional[Any] = None,
        kb_price_asof: bool = False,
        price_size_cap: bool = False,
    ) -> Dict[str, Any]:
        """L2.7 — hard-capped entry point: wraps `_compare_from_text_impl` in
        asyncio.wait_for(STREAM_HARD_CAP_SECONDS) so the non-streaming path
        gets the same ceiling the streaming path already has.

        WS1 (D1) — on the hard-cap timeout we NO LONGER return a bare scary
        `code:TIMEOUT` error for a valid query. Instead:
          - if at least one product has usable data → a best-available PARTIAL
            (success:true, metadata.partial:true) assembled from the stages
            that landed (specs/prices always, scores + verdict if they finished).
          - else → the existing INSUFFICIENT_DATA body (both products empty).
        A true `code:TIMEOUT` is reserved for the no-data case if even the
        partial build fails; the route maps it to HTTP 503 (D2), never 400.

        W1-3 (ENABLE_LLM_PREFLIGHT_BREAKER, default OFF) — the LLM preflight
        sits HERE, at the compare entry, and not at the OpenAI call sites: a
        check at the call sites saves the LLM call and still pays for the whole
        Serper / Bright Data / Firecrawl fan-out, which is the entire cost being
        attacked. With the `openai` breaker OPEN this returns the error envelope
        before a single paid provider is touched. The read is memoised, READ-ONLY
        and FAILS OPEN (see _llm_preflight_short_circuits), so a Redis blip can
        never become "the app refuses every compare". The SSE entry
        (compare_from_text_streaming) carries the same guard — it is the route
        the mobile client actually drives. Flag OFF: no breaker read, no record,
        the method is byte-identical.
        """
        if _llm_preflight_short_circuits():
            logger.warning(
                "[CIRCUIT] openai breaker OPEN — short-circuiting compare for "
                "query=%s BEFORE the provider fan-out",
                typed_text_tag(query),
            )
            return self._llm_unavailable_envelope()
        # S81-04 (R-S04-4): the chokepoint's spend lane (F1-6: chokepoint_lane(),
        # live by default) is exhausted (spent + the entry reserve >= cap) -> the
        # same coded LLM_UNAVAILABLE non-delivery BEFORE any paid provider work
        # (the W1-3 placement). Flag OFF: the `and` short-circuits before the
        # await (no coroutine, no new suspension point).
        if (_llm_spend_breaker.spend_breaker_enabled()
                and await _llm_spend_breaker.entry_refuses_async(_llm_spend_breaker.chokepoint_lane())):
            return self._llm_unavailable_envelope()
        # S81-06 (2.6 / R-S06-5): a request an ON role would refuse (consent below
        # 3 with ENABLE_OPENAI_PRE_V3 OFF, or anthropic with the key unset) gets the
        # existing LLM_UNAVAILABLE envelope BEFORE any provider work. Every role
        # flag OFF: four getenv reads, no consent read, no log.
        if _llm_router.compare_refuses_for_consent():
            logger.info("[ROUTER] consent update required at compare entry")
            return self._llm_unavailable_envelope()
        # INC-P2: the request's price_size capability (flag ON only) and the
        # UNFLAGGED log-only price trace, bound in THIS context so the impl task, its
        # price tasks and the timeout partial built here all share one trace dict.
        self._p2_bind_request(price_size_cap)
        _t0 = time.time()
        try:
            return await asyncio.wait_for(
                self._compare_from_text_impl(
                    query=query,
                    region=region,
                    include_specs=include_specs,
                    include_reviews=include_reviews,
                    include_pros_cons=include_pros_cons,
                    nocache=nocache,
                    selected_category=selected_category,
                    vision_products=vision_products,
                    user_preferences=user_preferences,
                    user_id=user_id,
                    explicit_pair=explicit_pair,
                    **({"output_lang": output_lang} if output_lang else {}),
                    # S81-10: forwarded only when a route passed it (the output_lang
                    # pattern), so every other caller makes the identical impl call.
                    **({"fragrance_gate": fragrance_gate} if fragrance_gate is not None else {}),
                    # S81-18 (R-G4-4): forwarded only when a route passed True.
                    **({"kb_price_asof": True} if kb_price_asof else {}),
                ),
                timeout=_text_check_cap(STREAM_HARD_CAP_SECONDS),
            )
        except _llm_router._abs.LLMUnavailableError:
            # S81-06 (R-S06-2): under ANY role flag ON an LLMUnavailableError out
            # of the compare is the coded LLM_UNAVAILABLE non-delivery; flags OFF
            # it propagates exactly as at base.
            if _llm_router.any_role_enabled():
                return self._llm_unavailable_envelope()
            raise
        except asyncio.TimeoutError:
            elapsed = time.time() - _t0
            self._late_image_drain_now()  # INC-I2a (R-11)
            # WS1 (D1) — best-available partial if any product has data.
            if self._partial_has_usable_data():
                try:
                    partial = self._build_partial_response(elapsed_seconds=elapsed)
                    logger.warning(
                        "[L2.7] compare_from_text hard-cap %.1fs hit for query=%s "
                        "— returning best-available PARTIAL (success:true)",
                        STREAM_HARD_CAP_SECONDS, typed_text_tag(query),
                    )
                    return partial
                except Exception as e:  # noqa: BLE001 — fall through to graceful error
                    # U8d R8 / UF3: an ERROR line is a Sentry event -- the
                    # query's length only, never its text or a hash of it.
                    logger.error(
                        "[L2.7] partial build failed after hard-cap for query length=%d: %s",
                        len(query), e, exc_info=True,
                    )
            # No usable data (or partial build failed) — INSUFFICIENT_DATA when
            # we at least resolved the products; else the friendly TIMEOUT body
            # (route → HTTP 503, never 400; no scary copy).
            logger.warning(
                "[L2.7] compare_from_text hard-cap %.1fs hit for query=%s "
                "— no usable partial; returning graceful timeout",
                STREAM_HARD_CAP_SECONDS, typed_text_tag(query),
            )
            # BLOCKER 3 (2026-07-06) — products RESOLVED (identity stashed in the
            # early buffer or the post-gather stash) but neither carried usable
            # specs/price ⇒ INSUFFICIENT_DATA (not the bare TIMEOUT). Consult the
            # early buffer too so a both-price-hang mid-gather cancel (which never
            # reaches the post-gather stash) is still classified as resolved-but-empty.
            if self._partial_product_data or self._early_specs_buffer_list():
                # S78-F8 (ENABLE_ALL_TIMEOUT_CAP_AS_TIMEOUT, read per call) -- every
                # product's Phase-1 data races timed out or were cut: the base
                # TIMEOUT body (route -> 503), one WARNING line (rulings R6/R7).
                if self._cap_all_data_races_timed_out():
                    _p, _rec, _to = self._cap_timeout_log_counts()
                    logger.warning(
                        "[L2.7] hard-cap: every Phase-1 data race timed out or was cut "
                        "(products=%d, data races recorded=%d, timed out=%d) "
                        "for query=%s -- reporting TIMEOUT, not INSUFFICIENT_DATA",
                        _p, _rec, _to, typed_text_tag(query),
                    )
                    return {
                        "success": False,
                        "error": TIMEOUT_FRIENDLY_MESSAGE,
                        "code": "TIMEOUT",
                        "elapsed_seconds": round(elapsed, 2),
                        "total_cost": self.total_cost,
                    }
                return {
                    "success": False,
                    "error": "Comparison data was incomplete — choose different products.",
                    "code": "INSUFFICIENT_DATA",
                    "elapsed_seconds": round(elapsed, 2),
                    "total_cost": self.total_cost,
                    "api_calls": self.api_calls,
                }
            return {
                "success": False,
                "error": TIMEOUT_FRIENDLY_MESSAGE,
                "code": "TIMEOUT",
                "elapsed_seconds": round(elapsed, 2),
                "total_cost": self.total_cost,
            }

    async def _compare_from_text_impl(
        self,
        query: str,
        region: str = "bahrain",
        include_specs: bool = True,
        include_reviews: bool = True,
        include_pros_cons: bool = True,
        nocache: bool = False,
        selected_category: Optional[str] = None,
        vision_products: Optional[List[Dict]] = None,
        user_preferences: Optional[Dict[str, Any]] = None,
        user_id: Optional[str] = None,
        explicit_pair: Optional[Tuple[str, str]] = None,
        output_lang: Optional[str] = None,
        fragrance_gate: Optional[Any] = None,
        kb_price_asof: bool = False,
    ) -> Dict[str, Any]:
        """Main entry point for text-based comparisons (post-L2.7 inner impl).

        explicit_pair: when provided (Bundle B dual-shape), the service
        skips parse_product_query() and trusts the caller's pair.
        """
        start_time = datetime.now()
        self.total_cost = 0.0
        self.api_calls = 0
        self.gpt_calls = 0
        self.serper_calls = 0
        self._shopping_items_cache = {}
        # COST-METER (#66): a FRESH per-request ledger; every task this compare
        # spawns copies the context and appends into this same list.
        self._openai_ledger = start_openai_ledger()
        if kb_price_asof:
            self._kb_price_asof = True  # S81-18 (R-G4-4): the client renders as_of
        # S81-06 (F1-9): the llm ledger + escalation scope in the PARENT task,
        # before any tracked call; every role flag OFF binds nothing.
        _llm_router.bind_request_scope()

        # I5.6 lever-2 — bound to None at the top so the outer exception handler
        # can always cancel it (an exception raised before the kickoff line would
        # otherwise NameError on the cancel in the handler).
        _profile_task = None
        _rv_fragrance_pair = False  # INC-R1: True only when the resolver rewrote both sides

        # FANOUT-STARVE D7 (FS-R4) -- the compare deadline the Phase-2 residual guard
        # reads (under its flag only): the outer wait_for in compare_from_text was
        # armed with STREAM_HARD_CAP_SECONDS a few microseconds ago.
        self._compare_deadline = time.monotonic() + STREAM_HARD_CAP_SECONDS
        self._phase2_skipped = False
        self._tier_fill_skipped = []  # S78-TG: per-run reset

        # Phase 2A.1 — orchestrator-level stage timings (only allocated when flag is on)
        orchestrator_timings = {} if _debug_timings_enabled() else None

        # L2.9 — per-request source_trace collector. Always-on observability
        # for which tiers fired for each race (price / specs / reviews /
        # image). Populated by `_fetch_product_data` then merged into
        # response.metadata.source_trace at response build time.
        self._source_trace: Dict[str, Any] = {}
        self._tier15_routes = {}
        self._parked_price = {}  # Fix A — per-request parked-price stash reset
        self._price_candidates = {}  # per-request retained price candidates (re-selection)
        # WS-G G3 — bind a fresh per-request provider-attempt collector (mirrors
        # the _source_trace reset above; published on the module ContextVar so the
        # module-level render scrapers append into it). Always-on, $0.
        self._init_provider_attempts()

        # WS1 (D1) — reset the best-available partial stash for this run. The
        # build context carries everything _build_partial_response needs that is
        # NOT a fetched stage (query/region/category/cache flag/prefs). Stages
        # are stashed below as they land.
        #
        # CLEANUP-4(b) — seed a best-effort category at init ($0, deterministic) so
        # a hard-cap timeout that fires DURING category resolution (before the real
        # `_partial_build_ctx.update` below) still renders a sensible category
        # instead of a bare "other". The real resolved category overwrites this the
        # moment resolution completes; this only matters on the narrow
        # mid-resolution timeout window. Prefer a confident name/query hit, else the
        # user's chip, else "other".
        _seed_category = classify_category_from_text(query)
        if _seed_category == "other" and selected_category:
            _seed_category = canonicalize_category(selected_category)
        self._partial_build_ctx = {
            "query": query,
            "region": region,
            "from_cache": not nocache,
            "user_preferences": user_preferences,
            "category_used": _seed_category,
            "category_switched": False,
            "original_category": None,
            # S81-18b: the request's language for the partial build (absent -> base bytes).
            **({"output_lang": output_lang} if output_lang else {}),
        }
        self._partial_product_data = None
        self._late_images = {}  # INC-I2a: per-run reset
        self._partial_scoring_result = None
        self._partial_product_names = None
        self._partial_comparison = None
        self._verdict_model_downgraded = False  # #268 R2.5 — per-run reset
        # Launch degradation fix (2026-07-06) — reset the early identity+specs
        # buffer to two empty slots so a reused per-request instance never leaks a
        # prior run's stashed products.
        self._early_specs_buffer = [None, None]
        self._phase1_race_outcomes = {}  # S78-F8 -- per-run reset

        # L1 content safety pre-filter (spec sec 5.2). Runs on the canonical query
        # string — for explicit_pair shape, this is the concatenated "A vs B"
        # form (validator already built it in text_routes.py), so the joined
        # surface is checked even on dual-shape input.
        from app.services.content_safety_service import get_content_safety_service
        from app.services.audit_service import log_content_blocked
        _safety = get_content_safety_service()
        _l1 = _safety.check_query_intent(query)
        if not _l1.allowed:
            _fire_and_forget(
                log_content_blocked(
                    layer="query_prefilter",
                    query_hash=hashlib.sha256(query.encode("utf-8")).hexdigest(),
                ),
                "log_content_blocked(query_prefilter)",
            )
            return {
                "success": False,
                "error": "We don't compare this category",
                "code": "CONTENT_UNAVAILABLE",
                "layer": "query_prefilter",
            }

        try:
            # Step 1: Resolve products list (vision > explicit_pair > GPT parser)
            if vision_products and len(vision_products) >= 2:
                products = []
                for vp in vision_products[:2]:
                    brand = vp.get("brand", "Unknown")
                    vname = vp.get("name", "Unknown Product")
                    full = f"{brand} {vname}".strip()
                    # A3/A4: deterministic per-name classify (supplements ride the
                    # is_supplement_query branch inside classify_category_from_text);
                    # the authoritative pair category is resolved + written back below.
                    category = classify_category_from_text(full)
                    products.append({
                        "brand": brand, "name": vname,
                        "variant": vp.get("size_or_count"),
                        "category": category, "search_query": full, "_vision": True, **_vision_identity_fields(vp),
                    })
                parsed = {}
            elif explicit_pair:
                # Dual-shape (Bundle B): user explicitly typed both halves. Skip
                # parse_product_query() but still run sanitize_prompt_input on each
                # half so the same injection defense applies regardless of shape.
                from app.utils.prompt_sanitizer import sanitize_prompt_input
                products = []
                for raw in explicit_pair[:2]:
                    safe = sanitize_prompt_input(raw, max_length=80)
                    # A3/A4: deterministic per-name classify; the authoritative
                    # pair category is resolved (+ A2b escalation) + written back below.
                    category = classify_category_from_text(safe)
                    products.append({
                        "brand": "", "name": safe, "variant": None,
                        "category": category, "search_query": safe, "_explicit": True,
                    })
                parsed = {"comparison_type": "value"}
                # INC-TYPO1 TYPO-CORRECTION (ENABLE_TYPO_CORRECTION, read first): one word typed one
                # letter off becomes the one stored product's word, in the Step-1 dict and the pair.
                if _typo_correction.typo_correction_enabled():  # INC-TYPO1 sync hook
                    explicit_pair = await _typo_correction.correct_explicit_pair(products, explicit_pair)
                typed_text.note_names(products)  # LOG-RED-2: before the resolver's names
                # INC-R1 RESOLVE-OR-ASK (ENABLE_PRODUCT_RESOLVER, read FIRST): resolve both typed
                # names once, before the pair category; an ask refusal returns here, before the
                # fragrance gate, the profile task, the KB task and any fetch.
                if _product_resolver.product_resolver_enabled():  # INC-R1 sync hook
                    _rv_refusal, _rv_fragrance_pair = await self._resolve_explicit_pair(
                        products, selected_category, start_time,
                    )
                    if _rv_refusal is not None:
                        return _rv_refusal
            else:
                logger.info("Parsing query: %s", typed_text_tag(query))
                # FANOUT-STARVE D8 (FS-R3): the one Step-1 seam (pre-split, then
                # the stall guard; both flags OFF = the bare parse). No cost is
                # tracked when no LLM ran (n5); the marks ride the partial ctx (m9).
                parsed, usage = await self._parse_with_budget(query)
                _marks = _parse_marks(parsed)
                if not _marks:
                    self._track_gpt_cost(usage)
                elif self._partial_build_ctx is not None:
                    self._partial_build_ctx.update(_marks)

                if not parsed.get("products") or len(parsed["products"]) < 2:
                    # W4-9 R2(b): ship `parsed` with ONLY `products` — the
                    # parser's own `error` key must never reach the wire.
                    return {
                        "success": False,
                        "error": PRODUCT_PARSE_FAILURE_MESSAGE,
                        "parsed": {"products": parsed.get("products") or []},
                    }

                products = parsed["products"][:2]
                typed_text.note_names(products)  # LOG-RED-2: the parsed names

            # A3 / FIX-1 — Determine the AUTHORITATIVE pair category. On the q=
            # parser path the LLM-emitted products[i]["category"] is the
            # full-context judgment and is authoritative (a blunt name keyword
            # must not override it); on explicit_pair / vision the field is only
            # the deterministic stub, so name detection drives. parser_path is
            # True only when neither vision nor explicit_pair was supplied.
            # FS-R3 m1: the pre-split / stall-guard fallback carries the keyword
            # stub category, never the LLM's word, so it takes the explicit path
            # (parser_path False) and may escalate to A2b exactly as the app does.
            _parser_path = not (vision_products or explicit_pair or _parse_marks(parsed))
            category_used, category_switched, original_category = (
                await _resolve_pair_category(
                    products, selected_category,
                    parser_path=_parser_path or _rv_fragrance_pair,  # INC-R1 (R1-8) sync
                )
            )
            # S81-10 (ENABLE_FRAGRANCE_ONLY_GATE): the chip-free post-resolve decision,
            # only when the route passed its pre-consume decision (never with the flag
            # OFF, never from /text/quick, the price warmer or the URL path). A refusal
            # returns before the write-back, the profile task and any fetch; the route's
            # existing failure arm refunds it.
            if fragrance_gate is not None:
                _gate_verdict = await _category_gate.post_resolve_refusal(
                    fragrance_gate, products, parser_path=_parser_path,
                    selected_category=selected_category, category_used=category_used,
                    classify=classify_category_llm,
                )
                if _gate_verdict.refused is not None:
                    await _category_gate.record_refusal_async(fragrance_gate.subject)
                    _category_gate.log_refused("post_resolve", _gate_verdict.refused)
                    return {
                        **_category_gate.refusal_result(_gate_verdict.refused),
                        "elapsed_seconds": (datetime.now() - start_time).total_seconds(),
                        "total_cost": self.total_cost,
                        "api_calls": self.api_calls,
                    }
                if _gate_verdict.form_override and category_used != "fragrances":
                    category_used, category_switched, original_category = (
                        _category_gate.form_override_category(selected_category)
                    )
                # F1-2: the overridden product's own stub joins the pair category (B1).
                _category_gate.apply_form_override_stubs(_gate_verdict, products)

            # WS1 (D1) — fold the resolved category context into the partial
            # build ctx so a hard-cap timeout after this point can still build
            # a correctly-categorized partial response.
            # B1 (S80): the per-product categories captured BEFORE the pair write-back
            # below (read only under ENABLE_RESULT_STATUS_METADATA; unused with the
            # flag OFF, never serialised there).
            product_categories = [canonicalize_category(_p.get("category")) for _p in products]
            if self._partial_build_ctx is not None:
                self._partial_build_ctx.update({
                    "category_used": category_used,
                    "category_switched": category_switched,
                    "original_category": original_category,
                    "product_categories": product_categories,
                })

            # A3 KEYSTONE WRITE-BACK — stamp the resolved category onto BOTH
            # per-product dicts so _fetch_product_data -> result["category"]
            # (scoring, spec-schema, category-aware source discovery) all key off
            # the TRUE category, not the deterministic "other" stub. Must happen
            # before the _fetch_product_data gather below.
            for _p in products:
                _p["category"] = category_used

            # I5.6 lever-2 — start the behavioral-profile + demographics fetch
            # CONCURRENTLY with the product-data gather. Both fetches depend ONLY
            # on user_id (known here) and have zero dependency on product_data, so
            # kicking them off now overlaps their Supabase round-trips with the
            # product gather instead of running them sequentially after it. The
            # task is awaited at its original site below (just before scoring), so
            # scoring still consumes the same behavior_profile and the verdict the
            # same demographics_profile — zero quality change, pure latency. The
            # early-return paths between here and the await CANCEL this task so no
            # orphaned coroutine is left pending.
            if user_id:
                _profile_task = asyncio.ensure_future(asyncio.gather(
                    self._fetch_behavior_profile(user_id),
                    get_user_demographics(user_id),
                ))

            # S81-18 H0 (ENABLE_KB_FIRST_SERVE, read once per compare): ONE bounded,
            # total task reads both kb_product_card rows; OFF writes nothing.
            if kb_serve.kb_first_serve_enabled():
                self._kb_cards_task = asyncio.ensure_future(kb_serve.fetch_cards(products, output_lang))
                self._kb_hit_marks = ["miss", "miss"]
                self._kb_views = [None, None]
            # SV0-EARLY (ENABLE_SV0_EARLY_READ): the stored price's read starts beside the live search.
            _sv0_early = _sv0.begin_early_read(products, query=query, explicit_pair=explicit_pair, region=region, category=category_used)
            # Step 2: Fetch data for each product (parallel)
            product_data = await asyncio.gather(
                self._fetch_product_data(products[0], region, include_specs, include_reviews, nocache, partial_slot=0),
                self._fetch_product_data(products[1], region, include_specs, include_reviews, nocache, partial_slot=1)
            )

            # WS1 (D1) — stash the assembled product data the moment Phase 1
            # completes. If the outer STREAM_HARD_CAP wait_for cancels us during
            # the slower Phase-2 / scoring / verdict stages below, the timeout
            # handler returns these specs+prices as a best-available partial
            # (success:true) rather than a bare scary code:TIMEOUT.
            self._partial_product_data = product_data

            # H6 (audit 2026-05-22): when both products' Phase 1 fetches
            # totally failed (specs=None AND price=None on both, meaning the
            # underlying gather caught exceptions for everything), bail out
            # instead of marching to scoring with all-MISSING_SCORE. The
            # deterministic tie-break in that path always picks product_0,
            # producing a fake "winner" with no data backing the verdict.
            if _phase1_completely_failed(product_data[0]) and _phase1_completely_failed(product_data[1]):
                logger.warning(
                    "INSUFFICIENT_DATA: both products' Phase 1 fetches returned None "
                    "for specs+price — refusing to score; query=%s region=%s",
                    typed_text_tag(query), region,
                )
                await _cancel_profile_task(_profile_task)
                return {
                    "success": False,
                    "error": "Comparison data was incomplete — choose different products.",
                    "code": "INSUFFICIENT_DATA",
                    "elapsed_seconds": (datetime.now() - start_time).total_seconds(),
                    "total_cost": self.total_cost,
                    "api_calls": self.api_calls,
                }

            # CATEGORY-AWARE FAIRNESS — pair-level comparable-unit reconciliation
            # (post-selection, pre-scoring). The pair targets a COMMON comparable
            # unit for `category_used` (storage GB / ml / count / net weight; the
            # user QUERY's explicit value, else the per-category default) and
            # RE-SELECTS each product to it from the candidates already fetched
            # this request (self._price_candidates — no new network). Both reach it
            # → show both; only one → pend only the other (unit_mismatch /
            # size_mismatch for fragrances); neither → both pending. So neither
            # scoring nor the verdict asserts an apples-to-oranges delta across a
            # different storage/volume/count. Fragrances retain the exact shipped
            # behavior (reconcile_pair_fairness delegates to reconcile_pair_sizes).
            try:
                reconcile_pair_fairness(
                    product_data, query, category_used,
                    candidates_by_name=self._price_candidates,
                )
            except Exception as _e:  # noqa: BLE001 — never block the response
                logger.warning("fairness reconciliation skipped (sync): %s", _e)
            # INC-P2 P2-7 (ENABLE_PRICE_NOT_LOST): cache a re-selected shown price
            # under the key the next identical request reads (bounded, swallowed).
            if _ps_mod.price_not_lost_enabled():
                await self._p2_cache_reselected(products, product_data, region)

            # W4-3 PRE-SCORING showable guard, ENABLE_PRESCORING_SHOWABLE_GUARD,
            # default OFF. The response chokepoint pends a non-showable price only
            # in the FINAL projection — after compute_scores below has picked the
            # winner from the raw amount and after generate_comparison was handed
            # it. Pend it HERE, in place. Order is load-bearing: AFTER fairness
            # (which can re-select a candidate with a different url) and BEFORE the
            # region-currency guard (a non-showable price pends in its own currency
            # with its own reason; the region guard then hits its `unavailable`
            # early-continue). Flag OFF: pure no-op.
            try:
                apply_prescoring_showable_guard(product_data)
            except Exception as _e:  # noqa: BLE001 — never block the response
                logger.warning("pre-scoring showable guard skipped (sync): %s", _e)

            # M13-11 PRE-SCORING region-currency guard (M18 CD-interactions-02),
            # ENABLE_REGION_CURRENCY_GUARD, default OFF. The response chokepoint
            # pends a currency-mismatched price only in the FINAL projection —
            # after compute_scores below has already picked winner_index /
            # dimension_winners from the raw amount and after generate_comparison
            # has been handed the raw product_data. Pend it HERE instead, in
            # place, so the price and value dimensions take their honest
            # missing-data path. Runs AFTER fairness (which can re-select a
            # candidate in a different currency). Flag OFF: pure no-op.
            try:
                apply_region_currency_guard(product_data, region)
            except Exception as _e:  # noqa: BLE001 — never block the response
                logger.warning("region-currency guard skipped (sync): %s", _e)
            await _sv0.fill_missing_prices(product_data, products, query=query, explicit_pair=explicit_pair, region=region, category=category_used, deadline=getattr(self, "_compare_deadline", None), **({"early": _sv0_early} if _sv0_early is not None else {}))

            # Fetch behavioral profile + demographics_profile if user is logged in.
            # I5.6 lever-2: the fetch was kicked off above (concurrent with the
            # product gather); here we just await the already-running task.
            behavior_profile = None
            demographics_profile = None
            if _profile_task is not None:
                behavior_profile, demographics_profile = await _profile_task

            # WS1 (D1) + Phase 3.1 — stash demographics into the partial build
            # ctx so a hard-cap timeout AFTER this point can still emit the
            # cohort proof line on the partial response (the partial path reads
            # ctx, not the local frame).
            if self._partial_build_ctx is not None:
                self._partial_build_ctx["demographics_profile"] = demographics_profile

            # Step 3: Compute deterministic scores
            scoring_service = get_scoring_service()
            t_score = time.perf_counter() if orchestrator_timings is not None else None
            # S3 L3 v2 (c) — cohort priors into the SCORE weights. When the user
            # has no explicit preferences but has demographics, seed cohort-
            # inferred preferences and pass them as cohort_profile (compute_scores
            # applies them ±10%, only when no explicit prefs). Fail-soft: any error
            # leaves cohort_profile=None (pure category-weighted scoring).
            cohort_profile = self._derive_cohort_profile(user_preferences, demographics_profile)
            scoring_result = scoring_service.compute_scores(
                product_data, preferences=user_preferences, behavior_profile=behavior_profile,
                cohort_profile=cohort_profile,
            )
            if orchestrator_timings is not None:
                orchestrator_timings["scoring_ms"] = round((time.perf_counter() - t_score) * 1000, 1)
            product_names = _display_product_names(product_data)
            scores_summary = scoring_service.build_scores_summary(scoring_result, product_names)

            # WS1 (D1) — scoring is done; stash it so a timeout during the
            # GPT verdict (~6.5s, the next slow stage) still yields a partial
            # response WITH real dimension scores + a deterministic winner,
            # not just bare specs/prices.
            self._partial_scoring_result = scoring_result
            self._partial_product_names = product_names

            # Step 4: Generate comparison (passes demographics_profile so the cohort
            # priors block in extraction_service can render when conditions are met).
            # M18 PO-prompts-02 — feed the actual data-quality signal into the
            # verdict prompt (flag OFF -> 'normal', the legacy hardcode).
            # S81-18 H8 (ENABLE_VERDICT_CACHE_LOG, read first inside): the would-hit
            # key line for an eligible compare; OFF -> None, nothing else read.
            _vkey = kb_serve.log_verdict_key(
                user_preferences=user_preferences, demographics_profile=demographics_profile,
                behavior_profile=behavior_profile, product_data=product_data,
                scores_summary=scores_summary, winner_index=scoring_result.get("winner_index", 0),
                lang=output_lang, category=category_used, comparison_quality=None,
                views=getattr(self, "_kb_views", None),
            )
            _verdict_quality = verdict_comparison_quality(product_data)
            t_verdict = time.perf_counter() if orchestrator_timings is not None else None
            _text_task = self._start_text_check(product_data)
            comparison, usage = await generate_comparison(
                product_data[0], product_data[1], region,
                parsed.get("comparison_type", "value") if not vision_products else "value",
                user_preferences=user_preferences,
                scores_summary=scores_summary, category=category_used,
                demographics_profile=demographics_profile,
                comparison_quality=_verdict_quality,
                score_winner_index=scoring_result.get("winner_index"),
                **({"output_lang": output_lang} if output_lang else {}),
            )
            if orchestrator_timings is not None:
                orchestrator_timings["verdict_ms"] = round((time.perf_counter() - t_verdict) * 1000, 1)
            self._track_gpt_cost(usage)
            kb_serve.seed_verdict_key(_vkey)  # S81-18 H8: seeded only after a successful verdict
            # #268 R2.5 — the verdict ran on the standard model (cap downgrade
            # or 429 fallback), as marked on generate_comparison's success
            # usage dict (R2.4).
            self._verdict_model_downgraded = (
                isinstance(usage, dict) and usage.get("model_downgraded") is True
            )

            if _text_task is not None:
                # S81-07m: the last half second of the request cap builds the result.
                comparison, _refusal = await self._finish_text_check(
                    _text_task, comparison, product_data, product_names,
                    scoring_result.get("winner_index", 0), query,
                    self._compare_deadline + _llm_router.MODERATION_OWN_SECONDS - 0.5,
                )
                if _refusal is not None:
                    return _refusal

            # WS1 (D1) — stash the finished verdict. From here on the remaining
            # work (trust validation, pros/cons pop, value badges, tradeoffs,
            # response build, L3 moderation) is sub-second; a timeout this late
            # is rare, but if it lands the partial response carries the real
            # GPT verdict instead of the templated fallback. NOTE: the pros/cons
            # pop below mutates `comparison` in place (moving product_N_pros/cons
            # onto product_data); stashing the reference here means the partial
            # path sees the same post-pop object — which is exactly what
            # build_comparison_response expects (it reads pros/cons off
            # product_data, and winner_declaration/reason/key_tradeoff off
            # comparison, none of which the pop removes).
            self._partial_comparison = comparison

            # Trust validation
            from app.services.trust_validation_service import validate_verdict
            verdict_validation = validate_verdict(comparison, scoring_result, category_used, products=product_data)

            # Extract pros/cons
            if include_pros_cons:
                # Bundle C v1 hot-fix (round 2) § 1a diagnostic — log BEFORE
                # the pop so we see whether the keys are present in the
                # parsed comparison dict at this stage. If keys ARE present
                # but lists are empty → GPT emitted [] (prompt issue still).
                # If keys are MISSING → upstream stripper. Always-on WARNING
                # level — appears in Railway prod logs without flag gate.
                logger.warning(
                    "PROS_POP_DIAGNOSTIC path=compare_from_text keys=%s "
                    "p0_pros_present=%s p1_pros_present=%s "
                    "p0_pros_type=%s p1_pros_type=%s "
                    "p0_pros_len=%s p1_pros_len=%s",
                    list(comparison.keys()),
                    "product_0_pros" in comparison,
                    "product_1_pros" in comparison,
                    type(comparison.get("product_0_pros")).__name__,
                    type(comparison.get("product_1_pros")).__name__,
                    len(comparison.get("product_0_pros") or []) if isinstance(comparison.get("product_0_pros"), list) else "non-list",
                    len(comparison.get("product_1_pros") or []) if isinstance(comparison.get("product_1_pros"), list) else "non-list",
                )
                product_data[0]["pros_cons"] = {
                    "pros": comparison.pop("product_0_pros", []),
                    "cons": comparison.pop("product_0_cons", []),
                }
                product_data[1]["pros_cons"] = {
                    "pros": comparison.pop("product_1_pros", []),
                    "cons": comparison.pop("product_1_cons", []),
                }

            # Compute value badges
            # M20 #102 — one shared implementation; the sync and streaming
            # sites must stay character-identical (they are copy-paste twins).
            scoring_service.apply_value_badges(product_data, scoring_result)

            # Compute tradeoffs and confidence
            tradeoffs = scoring_service.compute_tradeoff_pairs(
                scoring_result.get("dimension_winners", {}), product_names,
                scoring_result.get("winner_index", 0),
                scores=scoring_result.get("scores"),  # F4.2 sweep fallback
            )
            from_cache = not nocache
            confidence = scoring_service.compute_confidence(
                product_data, shopping_count=len(self._shopping_items_cache), cached=from_cache
            )

            await self._late_image_bind()  # INC-I2a (R-15): after the verdict, before the build
            elapsed = (datetime.now() - start_time).total_seconds()

            t_build = time.perf_counter() if orchestrator_timings is not None else None
            # L2.9 — emit metadata.source_trace when the collector accumulated
            # any per-product records. Absent when the orchestrator never ran
            # Phase 1 (e.g. early-return on content-safety block).
            _metadata_override: Dict[str, Any] = {}
            # WS-G G3 — attach the per-request provider attempts under the
            # EXISTING source_trace at races["price"]["attempts"] (strictly
            # additive; no-op when no render fired). Emit source_trace when it
            # carries per-product records OR provider attempts exist (a
            # render-only failure run still has CF-wall-vs-miss observability).
            _src_trace = getattr(self, "_source_trace", None)
            _prov_attempts = getattr(self, "_provider_attempts", None)
            if _src_trace or _prov_attempts:
                _metadata_override["source_trace"] = self._attach_provider_attempts(
                    _src_trace if isinstance(_src_trace, dict) else {}
                )
            # #268 R2.7 / C8 — additive, absent-unless-true (verdict_scrubbed
            # precedent): the served verdict ran on the standard model.
            if getattr(self, "_verdict_model_downgraded", False):
                _metadata_override["model_downgraded"] = True

            # INC-P4a B1 (ruling ORCH-P4A-E): the cache marks, read BEFORE the build swaps
            # each price for its public view (every `_` key dropped); ENABLE_KB_INGEST is
            # read first (off: None, nothing else read). Local only, never in a response.
            _kb_marks = kb_ingest.cache_marks(product_data)

            result = build_comparison_response(
                product_data=product_data,
                comparison=comparison,
                scoring_result=scoring_result,
                product_names=product_names,
                tradeoffs=tradeoffs,
                confidence=confidence,
                verdict_validation=verdict_validation,
                user_preferences=user_preferences,
                from_cache=from_cache,
                query=query,
                region=region,
                category_used=category_used,
                category_switched=category_switched,
                original_category=original_category,
                total_cost=self.total_cost,
                api_calls=self.api_calls,
                gpt_calls=self.gpt_calls,
                serper_calls=self.serper_calls,
                elapsed_seconds=elapsed,
                metadata=_metadata_override or None,
                # Phase 3.1 — cohort proof line. None when no cohort matched /
                # flag off / governorate or N missing → key omitted, badge hides.
                cohort_summary=self._build_cohort_summary(demographics_profile),
                # COST-METER (#66): the per-request OpenAI usage summary.
                openai_usage=summarize_openai_ledger(self._openai_ledger),
                product_categories=product_categories,  # B1 (S80)
                kb_views=getattr(self, "_kb_views", None),  # S81-11b
                output_lang=output_lang,  # S81-18b
            )
            # M18 PO-fact-check-10 — Decision 7 notice (additive metadata key).
            result = attach_data_freshness_notice(result)
            self._stamp_unit_metadata(result)  # FANOUT-STARVE: flag-ON-only keys
            if orchestrator_timings is not None:
                orchestrator_timings["response_build_ms"] = round((time.perf_counter() - t_build) * 1000, 1)
                orchestrator_timings["total_ms"] = round(
                    (datetime.now() - start_time).total_seconds() * 1000, 1
                )
                per_product = []
                for p in product_data:
                    t = p.pop("_stage_timings_ms", None)
                    if t:
                        per_product.append(t)
                orchestrator_timings["per_product"] = per_product
                result.setdefault("metadata", {})["stage_timings_ms"] = orchestrator_timings

            # Record whether the cohort priors block was active for this verdict.
            # Read by text_routes to write a `cohort_injected` user_events row
            # (powers vw_cohort_feedback_lift).
            if isinstance(result.get("metadata"), dict):
                result["metadata"]["cohort_injected"] = was_cohort_block_active(
                    demographics_profile
                )

            # L3 output moderation (spec sec 5.2). Joined verdict text + product
            # names + top review excerpts → omni-moderation-latest. Fails OPEN
            # on API exception (Build Principle #4). $0 — no _track_cost bump.
            # value_context is a per-product dict ({product_0, product_1} per
            # extraction_service.py:519). Flatten to a string before joining
            # — empty dicts are falsy and filtered by `filter(None,...)`, but
            # non-empty dicts pass through and crash str.join with
            # "expected str instance, dict found".
            _vc = comparison.get("value_context", "")
            if isinstance(_vc, dict):
                _vc = " ".join(str(v) for v in _vc.values() if v)
            _l3_text = " ".join(filter(None, [
                comparison.get("winner_declaration", ""),
                comparison.get("winner_reason", ""),
                comparison.get("key_tradeoff", ""),
                _vc,
                *product_names,
                *[
                    (h.get("text") if isinstance(h, dict) else str(h))
                    for pd in product_data
                    for h in (pd.get("reviews", {}) or {}).get("highlights", [])
                ][:10],
            ]))
            if _text_task is None:
                _l3 = await _safety.moderate_output(_l3_text)
                if not _l3.allowed:
                    _fire_and_forget(
                        log_content_blocked(
                            layer="moderation_api",
                            query_hash=hashlib.sha256(query.encode("utf-8")).hexdigest(),
                        ),
                        "log_content_blocked(moderation_api)",
                    )
                    return {
                        "success": False,
                        "error": "We don't compare this category",
                        "code": "CONTENT_UNAVAILABLE",
                        "layer": "moderation_api",
                    }

            # S81-17 / D05: the field_status exposure and the ONE ingest job (both
            # flags OFF: two env reads here and the one for the marks, nothing else).
            self._kb_ingest_tail(
                result, product_data, product_categories=product_categories,
                region=region, vision=bool(vision_products), marks=_kb_marks,
            )

            # Fire-and-forget: update behavioral profile (M6: tracked so
            # silent task failures surface as WARNING logs).
            if user_id:
                _fire_and_forget(
                    self._update_behavior_profile(user_id),
                    "behavior_profile_update",
                )

            return result

        except Exception as e:
            # S81-06 (R-S06-2): under ANY role flag ON an LLMUnavailableError (the
            # verdict's non-delivery) is the coded LLM_UNAVAILABLE envelope, never
            # INTERNAL_ERROR; flags OFF the base path below.
            if _llm_router.any_role_enabled() and isinstance(e, _llm_router._abs.LLMUnavailableError):
                logger.warning("Comparison error: %s", type(e).__name__)
                await _cancel_profile_task(_profile_task)
                return self._llm_unavailable_envelope()
            logger.error(f"Comparison error: {e}", exc_info=True)
            # I5.6 lever-2 — if the failure happened before the profile task was
            # awaited, cancel it so no orphaned coroutine is left pending.
            await _cancel_profile_task(_profile_task)
            # W4-9: the raw text went to the log above; the response carries
            # the unified envelope, never str(e).
            return {
                "success": False,
                "error": INTERNAL_ERROR_FRIENDLY_MESSAGE,
                "code": "INTERNAL_ERROR",
                "total_cost": self.total_cost,
            }
        finally:
            # D14: ONE health flush per compare (flag OFF: one env read). A bare
            # call that never awaits and never raises (no return in a finally).
            live_robots.flush_attempts()

    async def compare_from_text_streaming(
        self,
        query: str,
        region: str = "bahrain",
        include_specs: bool = True,
        include_reviews: bool = True,
        include_pros_cons: bool = True,
        nocache: bool = False,
        selected_category: Optional[str] = None,
        vision_products: Optional[List[Dict]] = None,
        user_preferences: Optional[Dict[str, Any]] = None,
        user_id: Optional[str] = None,
        explicit_pair: Optional[Tuple[str, str]] = None,
        output_lang: Optional[str] = None,
        fragrance_gate: Optional[Any] = None,
        kb_price_asof: bool = False,
        price_size_cap: bool = False,
    ):
        """Async generator version of compare_from_text that yields partial results."""
        start_time = datetime.now()
        self.total_cost = 0.0
        self.api_calls = 0
        self.gpt_calls = 0
        self.serper_calls = 0
        self._shopping_items_cache = {}
        # COST-METER (#66): the streaming entry binds its own fresh ledger.
        self._openai_ledger = start_openai_ledger()
        # INC-P2: the stream twin of compare_from_text's capability + trace bind.
        self._p2_bind_request(price_size_cap)
        if kb_price_asof:
            self._kb_price_asof = True  # S81-18 (R-G4-4): the client renders as_of
        # S81-06 (F1-9): the stream twin of the impl's scope bind.
        _llm_router.bind_request_scope()

        # W1-3 (ENABLE_LLM_PREFLIGHT_BREAKER, default OFF) — the SAME preflight
        # the non-streaming entry runs, mirrored here because THIS is the entry
        # the app actually uses: the client calls SSE streamComparison() and only
        # falls back to POST /compare. Guarding one of the two entries would
        # leave the primary user path paying the full Serper / Bright Data /
        # Firecrawl cascade (measured on the non-streaming path: 22 search_web +
        # 2 bd_search_web calls) before failing at the LLM — i.e. the unit's
        # headline saving would not reach most real traffic. Emitted as an
        # `error` event, which is what the route's `had_error` branch already
        # keys the credit refund off. Placed before the L1 content-safety
        # prefilter for exact parity with the sync path, where the preflight sits
        # in compare_from_text and L1 lives inside _compare_from_text_impl.
        # Flag OFF: no breaker read, no record, byte-identical.
        if _llm_preflight_short_circuits():
            logger.warning(
                "[CIRCUIT] openai breaker OPEN — short-circuiting streaming "
                "compare for query=%s BEFORE the provider fan-out",
                typed_text_tag(query),
            )
            yield ("error", self._llm_unavailable_envelope())
            return
        # S81-04 (R-S04-4): the stream twin of the REST entry check above, before
        # the L1 content-safety prefilter; the `error` event is what the route's
        # refund branch keys off; the same chokepoint lane (F1-6). Flag OFF: no
        # await, byte-identical.
        if (_llm_spend_breaker.spend_breaker_enabled()
                and await _llm_spend_breaker.entry_refuses_async(_llm_spend_breaker.chokepoint_lane())):
            yield ("error", self._llm_unavailable_envelope())
            return
        # S81-06 (2.6): the stream twin of the REST consent gate.
        if _llm_router.compare_refuses_for_consent():
            logger.info("[ROUTER] consent update required at compare entry")
            yield ("error", self._llm_unavailable_envelope())
            return

        # M13-04 — deadline for the FULL stream (Phase 1 + the verdict/critique/
        # moderation tail). Computed at entry; the tail awaits are wrapped in
        # wait_for with the RESIDUAL budget when ENABLE_FULL_STREAM_DEADLINE is ON.
        # Flag OFF -> this local is unused and the tail stays unbounded (today).
        _full_deadline_on = _full_stream_deadline_enabled()
        _stream_deadline = time.monotonic() + STREAM_HARD_CAP_SECONDS
        # FANOUT-STARVE D7 (FS-R4) -- the same instant, recorded for the Phase-2
        # residual guard (read under its flag only).
        self._compare_deadline = _stream_deadline
        self._phase2_skipped = False
        self._tier_fill_skipped = []  # S78-TG: per-run reset

        # I5.6 lever-2 — bound to None at the top so the outer exception handler
        # can always cancel it (mirror of the sync path).
        _profile_task = None
        _rv_fragrance_pair = False  # INC-R1: True only when the resolver rewrote both sides

        def _tail_residual() -> float:
            """M13-04 — remaining budget for a post-Phase-1 tail await; floored so a
            nearly-spent budget still gives the await a brief chance, never 0."""
            return max(0.05, _stream_deadline - time.monotonic())

        async def _emit_stream_deadline_partial():
            """M13-04 — best-available PARTIAL when the post-Phase-1 tail exceeds the
            stream deadline. Mirrors the Phase-1 hard-cap salvage: a success:true
            PARTIAL from the stash when usable, else the STREAM_TIMEOUT soft-retry."""
            await _cancel_profile_task(_profile_task)
            self._late_image_drain_now()  # INC-I2a (R-11)
            if self._partial_has_usable_data():
                try:
                    _partial = self._build_partial_response(
                        elapsed_seconds=(datetime.now() - start_time).total_seconds()
                    )
                    logger.warning(
                        "[stream] full-stream deadline %.1fs hit for %s in the tail — "
                        "returning best-available PARTIAL (success:true)",
                        STREAM_HARD_CAP_SECONDS, typed_text_tag(query),
                    )
                    yield ("settle_complete", _partial)
                    yield ("complete", _partial)
                    return
                except Exception:  # noqa: BLE001 — fall through to STREAM_TIMEOUT
                    # U8d R8 / UF3: the query's length only, never its text or a hash.
                    logger.error(
                        "[stream] tail-deadline partial build failed for query length=%d",
                        len(query), exc_info=True,
                    )
            partial_response = {
                "success": False,
                "error": TIMEOUT_FRIENDLY_MESSAGE,
                "code": "STREAM_TIMEOUT",
                "partial": True,
                "elapsed_seconds": (datetime.now() - start_time).total_seconds(),
                "total_cost": self.total_cost,
                "api_calls": self.api_calls,
            }
            yield ("settle_complete", partial_response)
            yield ("complete", partial_response)

        # Phase 2A.1 — orchestrator-level stage timings (only allocated when flag is on)
        orchestrator_timings = {} if _debug_timings_enabled() else None

        # L2.9 — per-request source_trace collector. Always-on observability
        # for which tiers fired for each race (price / specs / reviews /
        # image). Populated by `_fetch_product_data` then merged into
        # response.metadata.source_trace at response build time.
        self._source_trace: Dict[str, Any] = {}
        self._tier15_routes = {}
        self._parked_price = {}  # Fix A — per-request parked-price stash reset
        self._price_candidates = {}  # per-request retained price candidates (re-selection)
        # WS-G G3 — bind a fresh per-request provider-attempt collector (mirror of
        # the sync path; published on the module ContextVar). Always-on, $0.
        self._init_provider_attempts()

        # Launch degradation fix (2026-07-06) — the streaming path previously had
        # NO partial stash at all, so a hard-cap on the data-fetch yielded a
        # zero-product STREAM_TIMEOUT that DISCARDED completed specs. Reset the same
        # best-available partial stash the sync path uses (+ the early buffer) so
        # the streaming TimeoutError handler can assemble a specs-carrying PARTIAL.
        # _partial_build_ctx is seeded below once the pair category resolves. Inert
        # (buffer empty) until the new TimeoutError branch reads it, and byte-
        # identical when _early_specs_stash_enabled() is OFF.
        self._partial_build_ctx = None
        self._partial_product_data = None
        self._late_images = {}  # INC-I2a: per-run reset
        self._partial_scoring_result = None
        self._partial_product_names = None
        self._partial_comparison = None
        self._verdict_model_downgraded = False  # #268 R2.5 — per-run reset
        self._early_specs_buffer = [None, None]
        self._phase1_race_outcomes = {}  # S78-F8 -- per-run reset

        # L1 content safety pre-filter (spec sec 5.2). Same gate as sync path —
        # blocked queries terminate the stream with an error event before any
        # parse/scrape work runs.
        from app.services.content_safety_service import get_content_safety_service
        from app.services.audit_service import log_content_blocked
        _safety = get_content_safety_service()
        _l1 = _safety.check_query_intent(query)
        if not _l1.allowed:
            _fire_and_forget(
                log_content_blocked(
                    layer="query_prefilter",
                    query_hash=hashlib.sha256(query.encode("utf-8")).hexdigest(),
                ),
                "log_content_blocked(query_prefilter)",
            )
            yield ("error", {
                "success": False,
                "error": "We don't compare this category",
                "code": "CONTENT_UNAVAILABLE",
                "layer": "query_prefilter",
            })
            return

        try:
            # Step 1: Parse the query
            yield ("status", {"message": "Parsing query...", "progress": 10})

            if vision_products and len(vision_products) >= 2:
                products = []
                for vp in vision_products[:2]:
                    brand = vp.get("brand", "Unknown")
                    vname = vp.get("name", "Unknown Product")
                    full = f"{brand} {vname}".strip()
                    # A3/A4: deterministic per-name classify (supplements ride the
                    # is_supplement_query branch inside classify_category_from_text);
                    # the authoritative pair category is resolved + written back below.
                    category = classify_category_from_text(full)
                    products.append({
                        "brand": brand, "name": vname,
                        "variant": vp.get("size_or_count"),
                        "category": category, "search_query": full, "_vision": True, **_vision_identity_fields(vp),
                    })
                parsed = {}
            elif explicit_pair:
                # Dual-shape (Bundle B): user explicitly typed both halves. Skip
                # parse_product_query() but still sanitize each half.
                from app.utils.prompt_sanitizer import sanitize_prompt_input
                products = []
                for raw in explicit_pair[:2]:
                    safe = sanitize_prompt_input(raw, max_length=80)
                    # A3/A4: deterministic per-name classify; the authoritative
                    # pair category is resolved (+ A2b escalation) + written back below.
                    category = classify_category_from_text(safe)
                    products.append({
                        "brand": "", "name": safe, "variant": None,
                        "category": category, "search_query": safe, "_explicit": True,
                    })
                parsed = {"comparison_type": "value"}
                # INC-TYPO1 TYPO-CORRECTION (ENABLE_TYPO_CORRECTION, read first): one word typed one
                # letter off becomes the one stored product's word, in the Step-1 dict and the pair.
                if _typo_correction.typo_correction_enabled():  # INC-TYPO1 stream hook
                    explicit_pair = await _typo_correction.correct_explicit_pair(products, explicit_pair)
                typed_text.note_names(products)  # LOG-RED-2: before the resolver's names
                # INC-R1 RESOLVE-OR-ASK (ENABLE_PRODUCT_RESOLVER, read FIRST): the stream twin;
                # an ask refusal is the terminal `error` event, before any fetch.
                if _product_resolver.product_resolver_enabled():  # INC-R1 stream hook
                    _rv_refusal, _rv_fragrance_pair = await self._resolve_explicit_pair(
                        products, selected_category, start_time,
                    )
                    if _rv_refusal is not None:
                        yield ("error", _rv_refusal)
                        return
            else:
                # FANOUT-STARVE D8 (FS-R3, n4): the same Step-1 seam as the REST
                # entry (the "Parsing query..." status above precedes it).
                parsed, usage = await self._parse_with_budget(query)
                if not _parse_marks(parsed):
                    self._track_gpt_cost(usage)

                if not parsed.get("products") or len(parsed["products"]) < 2:
                    # W4-9 R2(b): `parsed` carries ONLY `products` (mirror of
                    # the sync exit).
                    yield ("error", {
                        "success": False,
                        "error": PRODUCT_PARSE_FAILURE_MESSAGE,
                        "parsed": {"products": parsed.get("products") or []},
                    })
                    return

                products = parsed["products"][:2]
                typed_text.note_names(products)  # LOG-RED-2: the parsed names

            # A4 / FIX-1 — Determine the AUTHORITATIVE pair category (mirror of the
            # sync path via the shared _resolve_pair_category helper; the stream path
            # has NO _partial_build_ctx so that block is intentionally omitted).
            # parser_path mirrors the sync path: True only when neither vision nor
            # explicit_pair was supplied, so the LLM-emitted category is authoritative
            # on q=. The resolved category is then stamped onto BOTH per-product dicts
            # so _fetch_product_data -> result["category"] (scoring, spec-schema,
            # category-aware source discovery) keys off the TRUE category.
            # FS-R3 m1: the pre-split / fallback shape takes the explicit path.
            _parser_path = not (vision_products or explicit_pair or _parse_marks(parsed))
            category_used, category_switched, original_category = (
                await _resolve_pair_category(
                    products, selected_category,
                    parser_path=_parser_path or _rv_fragrance_pair,  # INC-R1 (R1-8) stream
                )
            )
            # S81-10 (ENABLE_FRAGRANCE_ONLY_GATE): the mirror of the sync post-resolve
            # decision; a refusal is the terminal `error` event (the route's had_error
            # arm refunds it), before the write-back, the profile task and any fetch.
            if fragrance_gate is not None:
                _gate_verdict = await _category_gate.post_resolve_refusal(
                    fragrance_gate, products, parser_path=_parser_path,
                    selected_category=selected_category, category_used=category_used,
                    classify=classify_category_llm,
                )
                if _gate_verdict.refused is not None:
                    await _category_gate.record_refusal_async(fragrance_gate.subject)
                    _category_gate.log_refused("post_resolve", _gate_verdict.refused)
                    yield ("error", {
                        **_category_gate.refusal_result(_gate_verdict.refused),
                        "elapsed_seconds": (datetime.now() - start_time).total_seconds(),
                        "total_cost": self.total_cost,
                        "api_calls": self.api_calls,
                    })
                    return
                if _gate_verdict.form_override and category_used != "fragrances":
                    category_used, category_switched, original_category = (
                        _category_gate.form_override_category(selected_category)
                    )
                # F1-2: the overridden product's own stub joins the pair category (B1).
                _category_gate.apply_form_override_stubs(_gate_verdict, products)
            # B1 (S80): the per-product categories captured BEFORE the pair write-back
            # (read only under ENABLE_RESULT_STATUS_METADATA; unused with the flag OFF).
            product_categories = [canonicalize_category(_p.get("category")) for _p in products]
            for _p in products:
                _p["category"] = category_used

            # Launch degradation fix (2026-07-06) — seed the partial build ctx now
            # that the pair category is resolved, so a hard-cap on the data fetch
            # below assembles a correctly-categorized PARTIAL (mirrors the sync
            # path's ctx). Minimal shape (_build_partial_response defaults the rest);
            # demographics_profile is intentionally absent — the _profile_task is
            # cancelled in the timeout handler before any partial build, so the
            # cohort badge simply hides on a stream partial.
            self._partial_build_ctx = {
                "query": query,
                "region": region,
                "from_cache": not nocache,
                "user_preferences": user_preferences,
                "category_used": category_used,
                "category_switched": category_switched,
                "original_category": original_category,
                "product_categories": product_categories,  # B1 (S80)
                # FANOUT-STARVE FS-R3 m9: the Step-1 marks ({} with the flags OFF).
                **_parse_marks(parsed),
                # S81-18b: the request's language for the partial build (absent -> base bytes).
                **({"output_lang": output_lang} if output_lang else {}),
            }

            # Step 2: Fetch product data
            yield ("status", {"message": "Fetching specs and prices...", "progress": 20})

            # I5.6 lever-2 — start the behavioral-profile + demographics fetch
            # CONCURRENTLY with the product-data gather (mirror of the sync path).
            # Both fetches depend only on user_id and have zero dependency on
            # product_data, so overlapping their Supabase round-trips with the
            # product gather is pure latency. Awaited at the original site below;
            # the timeout + INSUFFICIENT_DATA early-return paths cancel it.
            if user_id:
                _profile_task = asyncio.ensure_future(asyncio.gather(
                    self._fetch_behavior_profile(user_id),
                    get_user_demographics(user_id),
                ))

            # S81-18 H0 (ENABLE_KB_FIRST_SERVE, read once per compare): ONE bounded,
            # total task reads both kb_product_card rows; OFF writes nothing.
            if kb_serve.kb_first_serve_enabled():
                self._kb_cards_task = asyncio.ensure_future(kb_serve.fetch_cards(products, output_lang))
                self._kb_hit_marks = ["miss", "miss"]
                self._kb_views = [None, None]
            # SV0-EARLY (ENABLE_SV0_EARLY_READ): the stored price's read starts beside the live search.
            _sv0_early = _sv0.begin_early_read(products, query=query, explicit_pair=explicit_pair, region=region, category=category_used)
            # Bundle E § Decision 8 — hard 25s cap on the data-fetch step.
            # Wraps both products' fetches together so a single hung scraper
            # can't extend the stream beyond the budget. On timeout we yield
            # `settle_complete` with partial data + the backward-compat
            # `complete` event, then exit cleanly.
            try:
                product_data = await asyncio.wait_for(
                    asyncio.gather(
                        self._fetch_product_data(products[0], region, include_specs, include_reviews, nocache, partial_slot=0),
                        self._fetch_product_data(products[1], region, include_specs, include_reviews, nocache, partial_slot=1),
                    ),
                    timeout=STREAM_HARD_CAP_SECONDS,
                )
            except asyncio.TimeoutError:
                logger.warning(
                    "[stream] hard cap %.1fs exceeded while fetching product data for %s — "
                    "yielding settle_complete with partial response",
                    STREAM_HARD_CAP_SECONDS, typed_text_tag(query),
                )
                await _cancel_profile_task(_profile_task)
                self._late_image_drain_now()  # INC-I2a (R-11)
                # Launch degradation fix (2026-07-06) — SALVAGE the specs the LLM
                # already produced. If any product landed usable Phase-1 data
                # (identity+specs via the early buffer, or a price), assemble a
                # best-available success:true PARTIAL (mirrors the sync hard-cap
                # path) rather than the zero-product STREAM_TIMEOUT that discarded
                # completed specs — this is what stops the "This one's not loading"
                # dead-end for local-brand pairs. Guarded: any build failure (and
                # the flag-OFF / empty-buffer / both-hang paths, where
                # _partial_has_usable_data() is False) falls through to the EXISTING
                # STREAM_TIMEOUT body below verbatim → byte-identical when no specs
                # landed.
                if self._partial_has_usable_data():
                    try:
                        _partial = self._build_partial_response(
                            elapsed_seconds=(datetime.now() - start_time).total_seconds()
                        )
                        logger.warning(
                            "[stream] hard cap %.1fs hit for %s — returning "
                            "best-available PARTIAL (success:true)",
                            STREAM_HARD_CAP_SECONDS, typed_text_tag(query),
                        )
                        yield ("settle_complete", _partial)
                        yield ("complete", _partial)
                        return
                    except Exception as _pe:  # noqa: BLE001 — fall through to STREAM_TIMEOUT
                        # U8d R8 / UF3: the query's length only, never its text or a hash.
                        logger.error(
                            "[stream] partial build failed after hard-cap for query length=%d: %s",
                            len(query), _pe, exc_info=True,
                        )
                # WS1 (D2) — STREAM_TIMEOUT keeps its distinct code (the FE SSE
                # error branch handles both TIMEOUT and STREAM_TIMEOUT), but the
                # copy now obeys the no-scary-copy contract (was "Comparison
                # timed out — please try again." which leaks the forbidden "try
                # again"). `partial:true` marks it so the FE renders the soft
                # tap-to-retry state, not the generic error.
                partial_response = {
                    "success": False,
                    "error": TIMEOUT_FRIENDLY_MESSAGE,
                    "code": "STREAM_TIMEOUT",
                    "partial": True,
                    "elapsed_seconds": (datetime.now() - start_time).total_seconds(),
                    "total_cost": self.total_cost,
                    "api_calls": self.api_calls,
                }
                yield ("settle_complete", partial_response)
                yield ("complete", partial_response)
                return

            # H6 (audit 2026-05-22): same dual-failure guard as the sync path.
            # Refuse to march downstream when both products' fetches totally
            # failed — otherwise the SSE stream would yield empty `specs` +
            # `prices` events followed by a fake-winner verdict.
            if _phase1_completely_failed(product_data[0]) and _phase1_completely_failed(product_data[1]):
                logger.warning(
                    "INSUFFICIENT_DATA (stream): both products' Phase 1 fetches "
                    "returned None for specs+price — query=%s region=%s",
                    typed_text_tag(query), region,
                )
                await _cancel_profile_task(_profile_task)
                insufficient_response = {
                    "success": False,
                    "error": "Comparison data was incomplete — choose different products.",
                    "code": "INSUFFICIENT_DATA",
                    "elapsed_seconds": (datetime.now() - start_time).total_seconds(),
                    "total_cost": self.total_cost,
                    "api_calls": self.api_calls,
                }
                yield ("settle_complete", insufficient_response)
                yield ("complete", insufficient_response)
                return

            # CATEGORY-AWARE FAIRNESS — pair-level comparable-unit reconciliation
            # (post-selection, pre-scoring). Run BEFORE the `prices` SSE event so
            # the streamed price and the final `complete` response agree. The pair
            # targets a COMMON comparable unit for `category_used` (storage GB / ml
            # / count / net weight; the user QUERY's explicit value, else the
            # per-category default) and RE-SELECTS each product to it from
            # candidates already fetched this request (self._price_candidates — no
            # new network): both reach it → show both; only one → pend only the
            # other; neither → both pending. Fragrances retain the exact shipped
            # behavior (reconcile_pair_fairness delegates to reconcile_pair_sizes).
            try:
                reconcile_pair_fairness(
                    product_data, query, category_used,
                    candidates_by_name=self._price_candidates,
                )
            except Exception as _e:  # noqa: BLE001 — never block the stream
                logger.warning("fairness reconciliation skipped (stream): %s", _e)
            # INC-P2 P2-7: the stream twin of the sync cache-what-is-shown write.
            if _ps_mod.price_not_lost_enabled():
                await self._p2_cache_reselected(products, product_data, region)

            # W4-3 PRE-SCORING showable guard, ENABLE_PRESCORING_SHOWABLE_GUARD,
            # default OFF. Must run BEFORE the `specs` yield, the `prices` yield
            # and compute_scores, so the winner, the dimension winners and the
            # verdict input read the same price the user is allowed to see. Order
            # is load-bearing: AFTER fairness (which can re-select a candidate with
            # a different url) and BEFORE the region-currency guard (a non-showable
            # price pends in its own currency with its own reason; the region
            # guard then hits its `unavailable` early-continue). Flag OFF: pure
            # no-op.
            try:
                apply_prescoring_showable_guard(product_data)
            except Exception as _e:  # noqa: BLE001 — never block the stream
                logger.warning("pre-scoring showable guard skipped (stream): %s", _e)

            # M13-11 PRE-SCORING region-currency guard (M18 CD-interactions-02),
            # ENABLE_REGION_CURRENCY_GUARD, default OFF. Must run BEFORE the
            # `specs` yield, the `prices` yield and compute_scores: the `prices`
            # projection below builds its OWN pending block whose only pends are
            # the non-dict branch and is_price_showable (which takes no region and
            # cannot see a currency mismatch), so a foreign-currency amount was
            # flashed mid-stream and only retracted by the final `complete`, while
            # the winner was still decided by that amount. Runs AFTER fairness
            # (which can re-select a candidate in a different currency). Flag OFF:
            # pure no-op.
            try:
                apply_region_currency_guard(product_data, region)
            except Exception as _e:  # noqa: BLE001 — never block the stream
                logger.warning("region-currency guard skipped (stream): %s", _e)
            await _sv0.fill_missing_prices(product_data, products, query=query, explicit_pair=explicit_pair, region=region, category=category_used, deadline=(_stream_deadline if _full_deadline_on else None), **({"early": _sv0_early} if _sv0_early is not None else {}))

            # Yield specs (Bundle E S3 — piggyback image_url onto specs event
            # since both land together at end of Phase 1; avoids adding a new
            # SSE event type that frontend would need to subscribe to).
            yield ("specs", {
                "products": [
                    {
                        "brand": pd.get("brand"),
                        "name": pd.get("name"),
                        "specs": pd.get("specs"),
                        "fact_check": pd.get("fact_check"),
                        "image_url": pd.get("image_url"),
                    }
                    for pd in product_data
                ]
            })

            # Yield prices
            scoring_service = get_scoring_service()
            # SIB-1 (WS-5 / G5) — the SSE `prices` event must use the SAME
            # pending projection as the final `complete` response
            # (build_comparison_response's price-pending normalization), so an
            # estimated/sample/wrong-cheap price the final card pends is never
            # briefly flashed mid-stream, and a raw None / non-dict pends too
            # (SIB-5 parity). Project onto a COPY per product — do NOT mutate
            # product_data, because the final `complete` re-projects from the raw
            # dict (mutating here would double-pend / lose the real source). The
            # FE StreamingProductCard gates on price.amount != null, so a pending
            # shape (amount:None + unavailable:True) keeps the slot hidden during
            # streaming, then `complete` renders the calm pending line. Mirrors
            # the FIX-2 NO-FAB rating guard on the reviews event below.
            from app.services.price_service import make_pending_price
            prices_payload = {}
            for i, pd in enumerate(product_data):
                key = f"product_{i}"
                _name = pd.get("full_name") or pd.get("name") or ""
                _price = pd.get("price")
                _best = pd.get("best_price")
                _retailer = pd.get("retailer")
                if not isinstance(_price, dict):
                    # Raw None / non-dict → pending (SIB-5 parity).
                    _price = make_pending_price(currency="BHD", reason="pending_genuine")
                    _best = None
                    _retailer = None
                elif _price.get("unavailable") is not True and not is_price_showable(_name, _price, pd.get("category") or _infer_category_from_query(_name), enforce_correctness=True):
                    # Non-showable resolved price → pending (don't clobber an
                    # already-pending upstream reason like size_mismatch).
                    _price = make_pending_price(
                        currency=_price.get("currency") or "BHD",
                        reason="pending_genuine", size=_price.get("size"),
                    )
                    _best = None
                    _retailer = None
                prices_payload[key] = {
                    "brand": pd.get("brand"), "name": pd.get("name"),
                    # B7 — strip internal diagnostics (guard_rejected + _-keys) from the
                    # SSE price surface too (parity with the sync overview projection).
                    "price": public_price_view(_price), "best_price": _best,
                    "currency": pd.get("currency"), "retailer": _retailer,
                }
                # INC-P2 (ENABLE_PRICE_NOT_LOST): the SSE price surface carries what the
                # complete event's wire carries (the restore of a projected side, the
                # size stamp), computed over THIS block's own checked price.
                if _ps_mod.price_not_lost_enabled():
                    self._p2_sse_price(prices_payload[key], pd, _price, _best, _retailer,
                                       category_used, region)
            yield ("prices", prices_payload)

            # Yield reviews
            yield ("status", {"message": "Analyzing reviews...", "progress": 50})
            # WS-5 follow-up — SSE parity: scrub internal-score leaks from the
            # review_summary free GPT text (mirrors the non-streaming projection).
            from app.services.text_sanitize import scrub_review_summary
            yield ("reviews", {
                "products": [
                    {
                        "brand": pd.get("brand"), "name": pd.get("name"),
                        # FIX-2 — apply the A5 NO-FAB guard here too: a derived /
                        # estimated rating (rating_derived=True, set by
                        # gpt_review_aggregate or derive_rating_from_scores) must NOT
                        # surface as authoritative in the SSE intermediate event.
                        # Mirrors the non-streaming response_builder projection. Real
                        # review_count is preserved.
                        "rating": (None if pd.get("rating_derived") is True else pd.get("rating")),
                        "review_count": pd.get("review_count"),
                        "rating_verified": pd.get("rating_verified"),
                        "rating_source": pd.get("rating_source"),
                        # See response_builder.py:963 — same (X or {}).get fix.
                        # Regression: PYTHON-FASTAPI-J event ecaa64acab224c599c9aba3bb92dfc89.
                        "review_summary": scrub_review_summary(
                            _frame_reviews(pd.get("reviews") or {}).get("review_summary", {
                                "overall_sentiment": "mixed", "consensus": "",
                                "highlights": [], "review_volume": "minimal", "agreement_level": "moderate",
                            })),
                        # ITEM 1 — streaming parity with the non-streaming reviews
                        # section (response_builder.py): per-source retailer_quotes
                        # built in _fetch_product_data from REAL organic snippets.
                        "retailer_quotes": _frame_reviews(pd.get("reviews") or {}).get("retailer_quotes", []),
                        # S3 L2 — streaming parity with the non-streaming reviews
                        # section (response_builder). Flag-gated; None when
                        # ENABLE_YOUTUBE_SOURCE OFF / no signal.
                        "youtube_review_signal": _youtube_signal_for_response(pd),
                    }
                    for pd in product_data
                ]
            })

            # Bundle E Task 2.5 § Decision 8 — first_paint marks "all core
            # dimensions ready, frontend can paint the UI." Fires after
            # specs+prices+reviews land; before scoring/verdict.
            yield ("first_paint", {
                "products": [
                    {"brand": pd.get("brand"), "name": pd.get("name")}
                    for pd in product_data
                ]
            })

            # Fetch behavioral profile + demographics_profile.
            # I5.6 lever-2: the fetch was kicked off above (concurrent with the
            # product gather); here we just await the already-running task.
            behavior_profile = None
            demographics_profile = None
            if _profile_task is not None:
                behavior_profile, demographics_profile = await _profile_task

            # Step 3: Compute scores
            t_score = time.perf_counter() if orchestrator_timings is not None else None
            # S3 L3 v2 (c) — cohort priors into the score weights (fail-soft).
            cohort_profile = self._derive_cohort_profile(user_preferences, demographics_profile)
            scoring_result = scoring_service.compute_scores(
                product_data, preferences=user_preferences, behavior_profile=behavior_profile,
                cohort_profile=cohort_profile,
            )
            if orchestrator_timings is not None:
                orchestrator_timings["scoring_ms"] = round((time.perf_counter() - t_score) * 1000, 1)
            product_names = _display_product_names(product_data)
            scores_summary = scoring_service.build_scores_summary(scoring_result, product_names)

            from_cache = not nocache
            confidence = scoring_service.compute_confidence(
                product_data, shopping_count=len(self._shopping_items_cache), cached=from_cache
            )
            yield ("scores", {
                "scores": scoring_result.get("scores", {}),
                "dimension_winners": scoring_result.get("dimension_winners", {}),
                "winner_index": scoring_result.get("winner_index", 0),
                "win_margin": scoring_result.get("win_margin", 0),
                "confidence": confidence,
            })

            # Step 4: Generate verdict (passes demographics_profile so the cohort
            # priors block in extraction_service can render when conditions are met).
            yield ("status", {"message": "Generating verdict...", "progress": 80})
            # M18 PO-prompts-02 — feed the actual data-quality signal into the
            # verdict prompt (flag OFF -> 'normal', the legacy hardcode).
            # S81-18 H8 (ENABLE_VERDICT_CACHE_LOG, read first inside): the would-hit
            # key line for an eligible compare; OFF -> None, nothing else read.
            _vkey = kb_serve.log_verdict_key(
                user_preferences=user_preferences, demographics_profile=demographics_profile,
                behavior_profile=behavior_profile, product_data=product_data,
                scores_summary=scores_summary, winner_index=scoring_result.get("winner_index", 0),
                lang=output_lang, category=category_used, comparison_quality=None,
                views=getattr(self, "_kb_views", None),
            )
            _verdict_quality = verdict_comparison_quality(product_data)
            t_verdict = time.perf_counter() if orchestrator_timings is not None else None
            _text_task = self._start_text_check(product_data)
            # M13-04 — the verdict LLM call is the dominant post-Phase-1 tail cost
            # and was UNBOUNDED. Under ENABLE_FULL_STREAM_DEADLINE, bound it by the
            # residual stream budget and yield the best-available PARTIAL on expiry;
            # flag OFF -> await it directly (byte-identical, unbounded, as today).
            _verdict_coro = generate_comparison(
                product_data[0], product_data[1], region,
                parsed.get("comparison_type", "value") if not vision_products else "value",
                user_preferences=user_preferences,
                scores_summary=scores_summary, category=category_used,
                demographics_profile=demographics_profile,
                comparison_quality=_verdict_quality,
                score_winner_index=scoring_result.get("winner_index"),
                **({"output_lang": output_lang} if output_lang else {}),
            )
            if _full_deadline_on:
                try:
                    comparison, usage = await asyncio.wait_for(_verdict_coro, timeout=_tail_residual())
                except asyncio.TimeoutError:
                    async for _ev in _emit_stream_deadline_partial():
                        yield _ev
                    return
            else:
                comparison, usage = await _verdict_coro
            if orchestrator_timings is not None:
                orchestrator_timings["verdict_ms"] = round((time.perf_counter() - t_verdict) * 1000, 1)
            self._track_gpt_cost(usage)
            kb_serve.seed_verdict_key(_vkey)  # S81-18 H8: seeded only after a successful verdict
            # #268 R2.5 — same carrier read as the sync path.
            self._verdict_model_downgraded = (
                isinstance(usage, dict) and usage.get("model_downgraded") is True
            )

            if _text_task is not None:
                comparison, _refusal = await self._finish_text_check(
                    _text_task, comparison, product_data, product_names,
                    scoring_result.get("winner_index", 0), query,
                    _stream_deadline if _full_deadline_on else None,
                )
                if _refusal is not None:
                    yield ("settle_complete", _refusal)
                    yield ("complete", _refusal)
                    return

            from app.services.trust_validation_service import validate_verdict
            verdict_validation = validate_verdict(comparison, scoring_result, category_used, products=product_data)

            if include_pros_cons:
                # Bundle C v1 hot-fix (round 2) § 1a diagnostic — streaming path
                logger.warning(
                    "PROS_POP_DIAGNOSTIC path=compare_from_text_streaming keys=%s "
                    "p0_pros_present=%s p1_pros_present=%s "
                    "p0_pros_type=%s p1_pros_type=%s "
                    "p0_pros_len=%s p1_pros_len=%s",
                    list(comparison.keys()),
                    "product_0_pros" in comparison,
                    "product_1_pros" in comparison,
                    type(comparison.get("product_0_pros")).__name__,
                    type(comparison.get("product_1_pros")).__name__,
                    len(comparison.get("product_0_pros") or []) if isinstance(comparison.get("product_0_pros"), list) else "non-list",
                    len(comparison.get("product_1_pros") or []) if isinstance(comparison.get("product_1_pros"), list) else "non-list",
                )
                product_data[0]["pros_cons"] = {
                    "pros": comparison.pop("product_0_pros", []),
                    "cons": comparison.pop("product_0_cons", []),
                }
                product_data[1]["pros_cons"] = {
                    "pros": comparison.pop("product_1_pros", []),
                    "cons": comparison.pop("product_1_cons", []),
                }

            # Compute value badges
            # M20 #102 — one shared implementation; the sync and streaming
            # sites must stay character-identical (they are copy-paste twins).
            scoring_service.apply_value_badges(product_data, scoring_result)

            # Compute tradeoffs
            tradeoffs = scoring_service.compute_tradeoff_pairs(
                scoring_result.get("dimension_winners", {}), product_names,
                scoring_result.get("winner_index", 0),
                scores=scoring_result.get("scores"),  # F4.2 sweep fallback
            )

            # M20 #99/#110 — the SSE `verdict` event used to read GPT's index
            # while the `complete` event that follows carries the deterministic
            # one, so on a mismatch a streaming client saw the winner FLIP
            # mid-stream. Reconcile here, on the same `comparison` dict
            # build_comparison_response will later receive: the repair is
            # idempotent, so the WINNER_INDEX_MISMATCH warning still fires
            # exactly once per request.
            winner_index = reconcile_winner_prose(
                comparison, scoring_result, product_names, tradeoffs
            )
            # W4-12 — scrub the shared dict BEFORE the frame goes on the wire, so
            # the `verdict` frame ships what `complete` ships (the builder's own
            # call on the same dict is then a no-op that returns False).
            _verdict_scrubbed = scrub_verdict_prose(comparison, product_names, winner_index)
            # W4-12 (K12) — read the margin flag ONCE per stream; route it into
            # the builder so a mid-request flip cannot split verdict/complete.
            _single_margin_on = single_verdict_margin_enabled()
            win_margin = (
                _calibrated_gap(scoring_result) if _single_margin_on
                else scoring_result.get("win_margin", 0)
            )
            # Mirror build_comparison_response's `_scrubbed_winner_name_field`
            # fallback: an EMPTY declaration degrades to the product name, never
            # to an empty winner name.
            _verdict_winner_name = comparison.get("winner_declaration") or (
                product_names[winner_index]
                if 0 <= winner_index < len(product_names or []) else ""
            )

            yield ("verdict", {
                "winner": {
                    "product_index": winner_index,
                    "name": _verdict_winner_name,
                    "reason": comparison.get("winner_reason", ""),
                    "key_tradeoff": comparison.get("key_tradeoff", ""),
                    "margin": win_margin,
                },
                "value_context": comparison.get("value_context", ""),
                "best_for": comparison.get("best_for", {}),
                "personalized_insights": comparison.get("personalized_insights", []),
                "comparison": comparison,
                "winner_index": winner_index,
                "recommendation": comparison.get("winner_reason", ""),
                "key_differences": [],
            })

            # Step 5: Build complete response
            await self._late_image_bind()  # INC-I2a (R-15): after the verdict, before the build
            elapsed = (datetime.now() - start_time).total_seconds()

            t_build = time.perf_counter() if orchestrator_timings is not None else None
            # L2.9 — source_trace pass-through for streaming path. Same
            # contract as the non-streaming compare_from_text_impl call site.
            _metadata_override: Dict[str, Any] = {}
            # WS-G G3 — attach the per-request provider attempts under the
            # EXISTING source_trace at races["price"]["attempts"] (strictly
            # additive; no-op when no render fired). Emit source_trace when it
            # carries per-product records OR provider attempts exist (a
            # render-only failure run still has CF-wall-vs-miss observability).
            _src_trace = getattr(self, "_source_trace", None)
            _prov_attempts = getattr(self, "_provider_attempts", None)
            if _src_trace or _prov_attempts:
                _metadata_override["source_trace"] = self._attach_provider_attempts(
                    _src_trace if isinstance(_src_trace, dict) else {}
                )
            # W4-12 — the pre-verdict scrub emptied the reason (telemetry key).
            if _verdict_scrubbed:
                _metadata_override["verdict_scrubbed"] = True
            # #268 R2.7 / C8 — additive, absent-unless-true: the served verdict
            # ran on the standard model (same key as the sync build).
            if getattr(self, "_verdict_model_downgraded", False):
                _metadata_override["model_downgraded"] = True

            # INC-P4a B1 (ruling ORCH-P4A-E): the cache marks, read BEFORE the build swaps
            # each price for its public view (every `_` key dropped); ENABLE_KB_INGEST is
            # read first (off: None, nothing else read). Local only, never in a response.
            _kb_marks = kb_ingest.cache_marks(product_data)

            complete_response = build_comparison_response(
                product_data=product_data,
                comparison=comparison,
                scoring_result=scoring_result,
                product_names=product_names,
                tradeoffs=tradeoffs,
                confidence=confidence,
                verdict_validation=verdict_validation,
                user_preferences=user_preferences,
                from_cache=from_cache,
                query=query,
                region=region,
                category_used=category_used,
                category_switched=category_switched,
                original_category=original_category,
                total_cost=self.total_cost,
                api_calls=self.api_calls,
                gpt_calls=self.gpt_calls,
                serper_calls=self.serper_calls,
                elapsed_seconds=elapsed,
                metadata=_metadata_override or None,
                # Phase 3.1 — cohort proof line (streaming mirror of the sync path).
                cohort_summary=self._build_cohort_summary(demographics_profile),
                # COST-METER (#66): the per-request OpenAI usage summary (streaming mirror).
                openai_usage=summarize_openai_ledger(self._openai_ledger),
                product_categories=product_categories,  # B1 (S80)
                _single_margin=_single_margin_on,  # W4-12 (K12) — read once above
                kb_views=getattr(self, "_kb_views", None),  # S81-11b
                output_lang=output_lang,  # S81-18b
            )
            # M18 PO-fact-check-10 — Decision 7 notice (additive metadata key).
            complete_response = attach_data_freshness_notice(complete_response)
            self._stamp_unit_metadata(complete_response)  # FANOUT-STARVE: flag-ON-only keys
            if orchestrator_timings is not None:
                orchestrator_timings["response_build_ms"] = round((time.perf_counter() - t_build) * 1000, 1)
                orchestrator_timings["total_ms"] = round(
                    (datetime.now() - start_time).total_seconds() * 1000, 1
                )
                per_product = []
                for p in product_data:
                    t = p.pop("_stage_timings_ms", None)
                    if t:
                        per_product.append(t)
                orchestrator_timings["per_product"] = per_product
                complete_response.setdefault("metadata", {})["stage_timings_ms"] = orchestrator_timings

            # Mark cohort_injected on the complete response so route handler can
            # log a `cohort_injected` user_events row (powers vw_cohort_feedback_lift).
            if isinstance(complete_response.get("metadata"), dict):
                complete_response["metadata"]["cohort_injected"] = was_cohort_block_active(
                    demographics_profile
                )

            # Fire-and-forget: update behavioral profile (M6: tracked so
            # silent task failures surface as WARNING logs).
            if user_id:
                _fire_and_forget(
                    self._update_behavior_profile(user_id),
                    "behavior_profile_update",
                )

            # L3 output moderation (spec sec 5.2) — runs once before the
            # terminal events so a flagged response replaces the streamed
            # accumulator with a graceful refusal payload. Prior stream
            # events (specs/prices/reviews/scores/verdict) have already
            # reached the client; frontend treats `complete` with
            # success=false as the terminal refusal regardless of priors.
            # value_context is a per-product dict — flatten before joining
            # (see sync path comment above for the join-crash repro).
            _vc = comparison.get("value_context", "")
            if isinstance(_vc, dict):
                _vc = " ".join(str(v) for v in _vc.values() if v)
            _l3_text = " ".join(filter(None, [
                comparison.get("winner_declaration", ""),
                comparison.get("winner_reason", ""),
                comparison.get("key_tradeoff", ""),
                _vc,
                *product_names,
                *[
                    (h.get("text") if isinstance(h, dict) else str(h))
                    for pd in product_data
                    for h in (pd.get("reviews", {}) or {}).get("highlights", [])
                ][:10],
            ]))
            # M13-04 — bound the L3 output-moderation call under the residual
            # stream budget; flag OFF -> await directly (byte-identical).
            if _text_task is None:
                _mod_coro = _safety.moderate_output(_l3_text)
                if _full_deadline_on:
                    try:
                        _l3 = await asyncio.wait_for(_mod_coro, timeout=_tail_residual())
                    except asyncio.TimeoutError:
                        async for _ev in _emit_stream_deadline_partial():
                            yield _ev
                        return
                else:
                    _l3 = await _mod_coro
                if not _l3.allowed:
                    _fire_and_forget(
                        log_content_blocked(
                            layer="moderation_api",
                            query_hash=hashlib.sha256(query.encode("utf-8")).hexdigest(),
                        ),
                        "log_content_blocked(moderation_api)",
                    )
                    refusal = {
                        "success": False,
                        "error": "We don't compare this category",
                        "code": "CONTENT_UNAVAILABLE",
                        "layer": "moderation_api",
                    }
                    yield ("settle_complete", refusal)
                    yield ("complete", refusal)
                    return

            # Bundle E Task 2.3 § Decision 8 — settle_complete closes the
            # settle window; no further settle_update events can fire
            # after this. Existing `complete` event is preserved
            # immediately after for backward-compat with current EAS
            # builds that listen on `complete`.
            # S81-17 / D05: the field_status exposure and the ONE ingest job,
            # before the settle_complete yield (both flags OFF: two env reads, and
            # the one for the marks).
            self._kb_ingest_tail(
                complete_response, product_data, product_categories=product_categories,
                region=region, vision=bool(vision_products), marks=_kb_marks,
            )
            yield ("settle_complete", complete_response)
            yield ("complete", complete_response)

        except Exception as e:
            # S81-06 (R-S06-2): under ANY role flag ON an LLMUnavailableError in
            # the stream (the verdict call sits in this try) is the coded
            # LLM_UNAVAILABLE terminal event; flags OFF: the base INTERNAL_ERROR.
            if _llm_router.any_role_enabled() and isinstance(e, _llm_router._abs.LLMUnavailableError):
                logger.warning("Streaming comparison error: %s", type(e).__name__)
                await _cancel_profile_task(_profile_task)
                yield ("error", self._llm_unavailable_envelope())
                return
            logger.error(f"Streaming comparison error: {e}", exc_info=True)
            # I5.6 lever-2 — cancel the profile task if the failure happened
            # before it was awaited (mirror of the sync path).
            await _cancel_profile_task(_profile_task)
            # W4-9: the raw text went to the log above; the terminal event
            # carries the unified envelope, never str(e).
            yield ("error", {
                "success": False,
                "error": INTERNAL_ERROR_FRIENDLY_MESSAGE,
                "code": "INTERNAL_ERROR",
                "total_cost": self.total_cost,
            })
        finally:
            # D14: ONE health flush per compare, on the cancel / aclose / error
            # paths too (flag OFF: one env read). A bare call: never awaits, never
            # raises, never returns from the finally.
            live_robots.flush_attempts()

    # ============================================
    # Internal orchestration methods
    # ============================================

    @staticmethod
    def _derive_cohort_profile(
        user_preferences: Optional[Dict[str, Any]],
        demographics_profile: Optional[Dict[str, Any]],
    ) -> Optional[Dict[str, Any]]:
        """S3 L3 v2 (c) — seed cohort-inferred preferences from the user's
        demographics so compute_scores can nudge the dimension weights toward the
        cohort (±10%). Returns None (→ pure category-weighted scoring) when the
        user has EXPLICIT preferences (those win, ±30%), when demographics are
        absent, or on any error (fail-soft — cohort scoring must never break a
        comparison)."""
        if user_preferences:  # explicit prefs win; cohort is the weak default
            return None
        if not demographics_profile:
            return None
        try:
            from app.services.cohort_service import get_cohort_service
            seeded = get_cohort_service().seed_preferences(demographics_profile)
            # Only return when the cohort actually produced priorities — an empty
            # priorities list is a no-op for the weighting.
            if seeded and seeded.get("priorities"):
                return seeded
        except Exception as exc:  # noqa: BLE001 — cohort scoring is best-effort
            logger.debug("cohort_profile derivation skipped: %s", exc)
        return None

    @staticmethod
    def _build_cohort_summary(
        demographics_profile: Optional[Dict[str, Any]],
    ) -> Optional[Dict[str, Any]]:
        """INC-X9 COHORT-LINE-RETIRE (2026-11-11, unflagged): the cohort line is
        retired.

        This helper used to build the `cohort_summary` root block {peer_count,
        governorate} that the store binary renders as "+N shoppers in
        <governorate> leaned the same way". N was the sign-up survey group size
        (demographics_profile["cohort_match"]["n"]), not agreement on the pair,
        so the line was false; the owner ruled the badge removed (2026-10-22).
        It now returns None for every input, so no text / streaming / camera /
        partial response carries `cohort_summary` (the builder's existing omit
        path). The signature and the three call sites are kept; the builder
        still accepts a dict or None. ENABLE_COHORT_PERSONALIZATION, the
        verdict-prompt cohort block and `metadata.cohort_injected` are
        unchanged.
        """
        return None

    async def _fetch_behavior_profile(self, user_id: str) -> Optional[Dict[str, Any]]:
        """Fetch user's behavioral profile from Supabase."""
        try:
            from app.services.database_service import get_supabase_client
            supabase = get_supabase_client()
            # #115 — pre-scoring request-path read; run_db offloads under
            # ENABLE_SYNC_DB_OFFLOAD, inline (byte-identical) when OFF.
            result = await run_db(lambda: supabase.table("users").select("behavior_profile").eq("id", user_id).single().execute())
            if result.data and result.data.get("behavior_profile"):
                return result.data["behavior_profile"]
        except Exception as e:
            logger.debug(f"Failed to fetch behavior profile: {e}")
        return None

    async def _update_behavior_profile(self, user_id: str):
        """Fire-and-forget: update user's behavioral profile after comparison."""
        try:
            rebuild = behavior_profile_rebuild_enabled()  # D22c: read per call, first
            from app.services.behavior_service import get_behavior_service
            from app.services.database_service import get_supabase_client

            behavior_service = get_behavior_service()
            supabase = get_supabase_client()

            # #115 — the four serial round trips were the single largest W3
            # residual; each now routes through run_db (ENABLE_SYNC_DB_OFFLOAD,
            # inline when OFF). The comparison_feedback select gains a .limit()
            # mirroring the 50/200 bounds its siblings already carry — it was
            # the one unbounded read in the chain.
            comparison_columns = _PROFILE_COMPARISON_COLUMNS_V2 if rebuild else "category_used, products, created_at"
            event_columns = _PROFILE_EVENT_COLUMNS_V2 if rebuild else "event_type, metadata"
            comparisons = await run_db(lambda: supabase.table("comparisons").select(comparison_columns).eq("user_id", user_id).order("created_at", desc=True).limit(50).execute())
            feedback = await run_db(lambda: supabase.table("comparison_feedback").select("useful").eq("user_id", user_id).limit(200).execute())
            events = await run_db(lambda: supabase.table("user_events").select(event_columns).eq("user_id", user_id).order("created_at", desc=True).limit(200).execute())

            comparison_rows = comparisons.data or []
            event_rows = events.data or []
            if rebuild:
                comparison_rows, event_rows = _profile_rows_v2(comparison_rows, event_rows)
            profile = await behavior_service.build_behavior_profile(
                comparison_rows, feedback.data or [], event_rows,
            )
            await run_db(lambda: supabase.table("users").update({"behavior_profile": profile}).eq("id", user_id).execute())
        except Exception as e:
            note_if_guard_refusal(e, "structured_comparison_service.behavior_profile")
            logger.warning(f"Failed to update behavior profile: {e}")

    async def _late_image_bind(self) -> None:
        """INC-I2a (R-14, R-15): bind the late pictures just before the build. The
        override first (no wait); only entries whose override misses and whose job is
        pending are waited, in ONE asyncio.wait (never cancels) bounded by the run's
        residual; then the chooser. Empty registry: returns before any await."""
        entries = getattr(self, "_late_images", None)
        if not entries:
            return
        pending = {}
        for slot in sorted(entries):
            entry = entries[slot]
            if entry["closed"]:
                continue
            if _late_page_image_choice(entry["result"].get("price"), entry["is_vision"]):
                self._late_image_choose(slot, entry, 0)
            elif not entry["task"].done():
                pending[slot] = entry
        waited = 0
        if pending:
            w = _late_bind_wait_seconds(self._compare_deadline, time.monotonic())
            if w > 0:
                t0 = time.monotonic()
                await asyncio.wait([e["task"] for e in pending.values()], timeout=w)
                waited = int((time.monotonic() - t0) * 1000)
        for slot in sorted(entries):
            entry = entries[slot]
            if not entry["closed"]:
                self._late_image_choose(slot, entry, waited if slot in pending else 0)

    def _late_image_drain_now(self) -> None:
        """INC-I2a (R-11): at a hard cap, the bind's chooser on every open entry
        (wait_ms=0); pending jobs run on and cache."""
        entries = getattr(self, "_late_images", None)
        if not entries:
            return
        for slot in sorted(entries):
            entry = entries[slot]
            if not entry["closed"]:
                self._late_image_choose(slot, entry, 0)

    def _late_image_choose(self, slot: int, entry: Dict[str, Any], wait_ms: int) -> None:
        """INC-I2a chooser (one synchronous chain): the override on the CURRENT price,
        else the done job, else the Phase-1 page image (R-3), else None. Writes
        result['image_url'], logs the bind and page_override lines, closes the life."""
        result = entry["result"]
        task = entry["task"]
        url = _late_page_image_choice(result.get("price"), entry["is_vision"])
        if url:
            outcome, page = "override", "hit"
        else:
            url = None
            if task.done() and not task.cancelled() and task.exception() is None:
                url = task.result() or None
            if url:
                outcome = "cached" if entry["state"].get("cached") else "attached"
                page = "skipped"
            else:
                url = _late_page_image_choice(entry["price_phase1"], entry["is_vision"])
                if url:
                    outcome, page = "fallback", "fallback"
                else:
                    # INC-I2b B: the Shopping thumbnail, the LAST resort.
                    url = entry.get("shop_thumb") or None
                    if url:
                        outcome, page = "shopping", "skipped"
                    else:
                        url = None
                        outcome = "none" if task.done() else "missed_at_deadline"
                        page = "skipped"
        result["image_url"] = url
        logger.info("IMG_LATE bind product=%s outcome=%s wait_ms=%d", slot, outcome, wait_ms)
        logger.info("IMG_LATE page_override outcome=%s product=%s", page, slot)
        entry["state"]["open"] = False
        entry["closed"] = True

    async def _fetch_product_data(
        self, product_info: Dict, region: str, include_specs: bool, include_reviews: bool, nocache: bool = False,
        partial_slot: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Fetch all data for a single product.

        partial_slot (launch degradation fix, 2026-07-06): when 0/1 AND
        _early_specs_stash_enabled(), this product's `result` dict is registered
        into self._early_specs_buffer[partial_slot] the instant it is built and its
        specs are written back from a specs-task done-callback the moment they land
        — so a hard-cap cancel during the Phase-1 gather can still salvage them.
        None (the default, and every non-orchestrator caller) → no stash, exact
        pre-fix behaviour."""
        brand = product_info.get("brand", "")
        name = product_info.get("name", "")
        variant = product_info.get("variant")
        # KEYSTONE FIX: canonicalize so `category` keys the spec schema
        # (extract_specs), the critical-field fallback cascade, and the
        # per-product `result["category"]` (consumed by scoring) correctly.
        category = canonicalize_category(product_info.get("category"))
        search_query = product_info.get("search_query", f"{brand} {name} {variant or ''}")
        is_vision = product_info.get("_vision", False)

        # M18 PO-verdict-text-05 — dedup'd display identity (vision search_query
        # is '{brand} {name}' with a brand-prefixed camera name -> doubled).
        full_name, display_name = _product_display_identity(
            brand, name, variant, search_query, is_vision
        )

        result = {
            "brand": brand, "name": display_name, "full_name": full_name,
            "variant": variant, "category": category, "query": search_query,
        }

        # Launch degradation fix (2026-07-06) — register this product's `result`
        # dict into the per-request early buffer BY REFERENCE the instant it is
        # built (identity only; specs/price land later). The specs-task
        # done-callback (attached below) writes result['specs'] the moment specs
        # resolve, and the Phase-1 gather loop writes result['specs']/['price']
        # with the identical values on the happy path — so on a hard-cap cancel
        # DURING the gather the timeout handler can salvage whatever landed. Gated
        # by the flag + an explicit slot so every other caller (partial_slot None)
        # is byte-identical.
        _stash_early = (
            _early_specs_stash_enabled()
            and partial_slot is not None
            and isinstance(self._early_specs_buffer, list)
            and 0 <= partial_slot < len(self._early_specs_buffer)
        )
        if _stash_early:
            self._early_specs_buffer[partial_slot] = result

        # Phase 2A.1 — per-product stage timings (only allocated when flag is on)
        stage_timings = {} if _debug_timings_enabled() else None

        # L2.6 — per-race timeout caps (moved above the unified search for I5.6
        # so the price race can start concurrently with the unified search; the
        # dict is a plain literal with no dependencies). Each race is wrapped in
        # asyncio.wait_for so a single slow tier (e.g., 15s Tier 1.5 fan-out for
        # price) cannot drag the whole Phase 1 wall over the
        # STREAM_HARD_CAP_SECONDS budget. On timeout the race result is None
        # (handled below as `result[key] = None`); response_builder treats None
        # as missing data and `_validate_renderable` decides whether to surface
        # an INSUFFICIENT_DATA error.
        _PHASE1_TIMEOUTS = {
            "specs": 8.0,     # GPT-4o-mini extraction
            # I5.7 (Bundle B S2, Decision D pre-authorized): price 18s→15s. This
            # OUTER cap wraps the whole _get_price path (Tier 1 + escalation
            # decision + the now-12s inner fan_out race + Tier 3 estimate).
            # S3 L1.3 (gate M2b): the pre-fan_out window now also runs the
            # Shopify /products.json discovery, capped at 3s (wait_for 3.0). That
            # fits inside the ~3s headroom above the 12s fan_out — and because a
            # failed/slow catalog is negative-cached (30min, M2a), the 3s tax is
            # a rare FIRST-COLD edge, not per-query; the fan_out's 2-source/rank
            # early-exit absorbs the ~2s it might lose on that one query. KEPT at
            # 15 (NOT raised to 18 — that would risk the 30s STREAM_HARD_CAP on
            # Phase-2 + verdict). The 3s Shopify wait_for cancels its own inner
            # gather on timeout, so nothing survives to be orphaned at the cap.
            "price": _PRICE_RACE_TIMEOUT,  # Tier 1 + 1.5 (inner fan_out 12s); module-level + test-patchable
            "reviews": 10.0,  # Serper + GPT cleanup (measured 4-5s + headroom)
            "image_url": 5.0, # Serper Images + Tier 3 GPT fallback
        }

        # I5.6 (Bundle B S2) — start the price fetch CONCURRENTLY with the
        # unified search. _get_price runs its OWN search_product_prices +
        # Tier-1.5 cascade and has zero dependency on the unified-search result,
        # so kicking it off here (before the unified search is awaited) overlaps
        # the two walls instead of running them sequentially. Wrapped in the
        # same per-race wait_for cap + _timed_task as before; awaited below
        # inside the Phase-1 gather (added FIRST to phase1_tasks so the
        # result-key order is unchanged). Zero quality change — pure latency.
        # S78-F8 (R2) -- ONE hoisted flag read per product for the race record;
        # OFF (or partial_slot None): no callback, no post-loop write.
        _record_races = partial_slot is not None and _flag_on("ENABLE_ALL_TIMEOUT_CAP_AS_TIMEOUT")
        # INC-I2a (ENABLE_IMAGE_LATE_BIND, read ONCE per product): the picture leaves
        # the 5 s Phase-1 wait. OFF (or partial_slot None): the base image race below.
        _late = image_service.late_bind_enabled() and partial_slot in (0, 1)
        _late_fut = None
        _late_state = None
        _late_entry = None
        # S81-18 H1: the per-request card task (absent with the flag OFF, and for
        # every non-orchestrator caller: partial_slot None never serves from the KB).
        _kb = None
        _kb_task = getattr(self, "_kb_cards_task", None)
        if _kb_task is not None and partial_slot in (0, 1):
            try:
                _kb_cards = await _kb_task
                _kb = kb_serve.classify(
                    _kb_cards[partial_slot], category=category, region=region, now=kb_serve._now(),
                    accepts_asof=bool(getattr(self, "_kb_price_asof", False)),
                )
            except Exception as _kb_exc:  # noqa: BLE001 - a miss for this slot
                logger.warning("[KB_SERVE] classify failed: %s", type(_kb_exc).__name__)
                _kb = None
            if _kb is not None:
                self._kb_hit_marks[partial_slot] = _kb["hit"]
                self._kb_views[partial_slot] = _kb
        _kb_price = _kb["price"] if _kb else None
        _kb_specs = _kb["specs"] if (_kb and _kb["specs_complete"]) else None
        _kb_full = bool(_kb and _kb["hit"] == "full")
        if _kb_price is not None:
            # S81-18 H2: every eligible KB offer is a fairness candidate.
            self._seed_shortcircuit_candidates(full_name, kind="price_dicts", price_dicts=_kb["candidates"])
        _price_task = asyncio.ensure_future(asyncio.wait_for(
            _timed_task("price", (
                kb_serve.served(_kb_price) if _kb_price is not None
                else self._get_price(brand, name, variant, region, search_query, nocache, category)
            ), stage_timings),
            timeout=_PHASE1_TIMEOUTS["price"],
        ))
        if _late:
            # INC-I2a START: the picture job begins with the product (KB card first,
            # unchanged; else the late cascade), out of the Phase-1 wait. The unified
            # search reaches it through _late_fut (set sites (1) and (2) below).
            _late_fut = asyncio.get_running_loop().create_future()
            _late_state = {
                "open": True,
                "until": (self._compare_deadline - image_service.image_late_bind_reserve_seconds()
                          if self._compare_deadline is not None else None),
                "cached": False,
                "stored": False,
            }
            _late_coro = (
                kb_serve.served(_kb["image_url"]) if (_kb and _kb["image_url"])
                else image_service.get_product_image_url_late(
                    full_name, region=region, payload=_late_fut, variant=variant, state=_late_state,
                    **_image_relevance.relevance_kwargs(
                        brand, name, category, partial_slot, is_vision,
                        typed=_typed_image_text(product_info, full_name),
                    ),
                )
            )
            from app.utils.async_utils import fire_and_forget as _late_fire_and_forget
            _late_entry = {
                "task": _late_fire_and_forget(_late_image_job(
                    _timed_task("image_url", _late_coro, stage_timings),
                    image_service.image_late_max_seconds(), partial_slot, _late_state,
                ), "image_late_bind"),
                "fut": _late_fut, "state": _late_state, "result": result,
                "is_vision": is_vision, "price_phase1": None, "closed": False,
            }
            if not isinstance(getattr(self, "_late_images", None), dict):
                self._late_images = {}
            self._late_images[partial_slot] = _late_entry

        # Launch degradation fix (2026-07-06) — MIRROR the specs done-callback for
        # price, so the OPPOSITE salvage direction (price lands, specs hang) also
        # works: a mid-gather cancel that fires after the price resolved but before
        # the Phase-1 loop assigned result['price'] still exposes the landed price
        # (and a genuine BH price is exactly what the local-brand pairs resolve via
        # the new shopify_gcc adapter). Guarded identically: on a price
        # timeout/cancel _t.result() raises -> write nothing (same as today), and on
        # the happy path the Phase-1 loop overwrites with the identical value.
        if _stash_early:
            def _stash_price_cb(_t, _res=result):
                try:
                    _res["price"] = _t.result()
                except (asyncio.TimeoutError, asyncio.CancelledError, Exception):  # noqa: BLE001
                    pass
            _price_task.add_done_callback(_stash_price_cb)
        if _record_races:
            _price_task.add_done_callback(partial(self._record_phase1_race, partial_slot, "price"))

        async def _cleanup_orphan_price_task() -> None:
            """L5.3 (S3) — cancel + drain the speculative lever-1 price task if it
            never made it into (or through) the Phase-1 gather. Between the
            ensure_future kickoff above and the gather there are await points (the
            unified search; the supplements drug lookup) where a raise OR an
            external cancel (e.g. the outer STREAM_HARD_CAP_SECONDS wait_for) would
            otherwise leave _price_task running in the background — its scrapers
            (Firecrawl / Scrape.do / curl) keep burning, result discarded. Mirrors
            the lever-2 profile-task cleanup. No-op once the gather has resolved it
            (the happy path), so zero behaviour change there."""
            if not _price_task.done():
                _price_task.cancel()
                try:
                    await _price_task
                except (asyncio.CancelledError, Exception):  # noqa: BLE001
                    pass

        # I5.6 lever-1 orphan guard: any BaseException (incl. CancelledError)
        # raised in the window before/within the Phase-1 gather must not strand
        # the speculative price task. On the happy path _price_task is done by the
        # time the gather returns, so the cleanup is a no-op and the result/timing
        # path below is unchanged.
        # Launch degradation fix (2026-07-06) — bound to None so the except-drain
        # below can reference it even when include_specs is False / a raise fires
        # before the hoist.
        _specs_task = None
        try:
            # === Unified web search === (runs CONCURRENTLY with the price task
            # started above — I5.6: the price Serper round-trip is already in flight
            # via _price_task, so awaiting the unified search here overlaps the two
            # instead of running them sequentially. specs/reviews still consume the
            # resolved unified_search below.)
            unified_search = None
            if include_specs or include_reviews:
                specs_key = get_specs_cache_key(brand, name, variant)
                reviews_key = get_reviews_cache_key(brand, name, variant)
                specs_hit = (await _cache_get_async(specs_key)) if not nocache else None
                reviews_hit = (await _cache_get_async(reviews_key)) if not nocache else None
                # S81-18 H3: a KB-served leg needs no unified search (OFF: _kb_specs
                # None and _kb_full False, the base condition).
                if ((include_specs and not specs_hit and _kb_specs is None)
                        or (include_reviews and not reviews_hit and not _kb_full)):
                    t0 = time.perf_counter() if stage_timings is not None else None
                    _unified_query = f"{search_query} specifications reviews price"
                    if _flag_on("ENABLE_UNIFIED_SEARCH_BOUND"):
                        # FANOUT-STARVE D5 (FS-R8, default OFF): this await had no bound
                        # of its own and runs BEFORE specs/reviews launch, so a slow
                        # Serper rotation (up to 14 s + one attempt) sat on the product
                        # wall. On timeout the specs/reviews tasks receive an explicit
                        # EMPTY payload (never None: _get_specs / _get_reviews would
                        # re-search on None, two more Serper calls per product). Stated
                        # limit: under the flag the timed-out product's specs are
                        # extracted from an empty context and its reviews from none.
                        # FY19: the payload carries UNIFIED_TIMEOUT_MARK so neither
                        # _get_specs, the enriched re-cache nor get_reviews caches
                        # anything extracted from it (L1 or L2).
                        _unified_limit = _unified_search_timeout_seconds()
                        try:
                            unified_search = await asyncio.wait_for(
                                search_web(_unified_query, num_results=10),
                                timeout=_unified_limit,
                            )
                        except asyncio.TimeoutError:
                            logger.warning(
                                "[L2.6] unified search timeout (limit %.1fs)", _unified_limit,
                            )
                            unified_search = {"organic": [], UNIFIED_TIMEOUT_MARK: True}
                    else:
                        unified_search = await search_web(_unified_query, num_results=10)
                    if stage_timings is not None:
                        stage_timings["unified_search_ms"] = round((time.perf_counter() - t0) * 1000, 1)
                    self._track_serper_cost()

            if stage_timings is not None and "unified_search_ms" not in stage_timings:
                stage_timings["unified_search_ms"] = 0.0  # cache hit or skipped — no Serper call
            if _late_fut is not None and not _late_fut.done():
                _late_fut.set_result(unified_search)  # INC-I2a set site (1)

            # === Phase 1: specs + price + reviews (parallel) ===
            # D2 Intervention 1: reviews moved from Phase 2 to Phase 1. _get_reviews
            # has no dependency on specs — it just needs unified_search +
            # retailer_ratings (which can be None; reviews skips snippet
            # enrichment in that case).
            phase1_tasks = []
            phase1_keys = []

            drug_context = ""
            if include_specs and category == "supplements":
                try:
                    drugs = await find_matching_drugs(search_query, limit=5)
                    drug_context = format_drug_context(drugs)
                    if drug_context:
                        logger.info(f"Drug DB: found {len(drugs)} matches for '{search_query}'")
                except Exception as e:
                    logger.warning(f"Drug DB lookup failed: {e}")

            # (_PHASE1_TIMEOUTS defined above the unified search for I5.6 — reviews
            # was bumped 6.0 → 10.0 in the post-ec2751b hotfix because the measured
            # post-D2 floor is 4-5s, per memory/feedback_measure_before_optimize.md.)

            if include_specs:
                # Launch degradation fix (2026-07-06) — HOIST the specs task into a
                # named ensure_future (mirrors _price_task) so a done-callback can
                # write result['specs'] into the early buffer the instant specs land.
                # Kept in the SAME phase1_tasks position / wrapping / result-key
                # order, and the gather awaits it identically, so this is a pure
                # refactor: flag-OFF (or partial_slot None) no callback is attached
                # and the 4105-loop writes result['specs'] with the identical value.
                _specs_task = asyncio.ensure_future(asyncio.wait_for(
                    _timed_task("specs", (
                        kb_serve.served(_kb_specs) if _kb_specs is not None
                        else self._get_specs(brand, name, variant, category, search_query, nocache, search_results=unified_search, drug_context=drug_context)
                    ), stage_timings),
                    timeout=_PHASE1_TIMEOUTS["specs"],
                ))
                if _stash_early:
                    def _stash_specs_cb(_t, _res=result):
                        # Write the resolved specs into the SAME dict the buffer
                        # holds, the instant they land. Guarded: on timeout/cancel/
                        # error _t.result() raises → write nothing (specs stays None)
                        # so the both-hang case still degrades to INSUFFICIENT_DATA.
                        # On the happy path the gather loop overwrites with the
                        # identical value (deterministic — no observable divergence).
                        try:
                            _res["specs"] = _t.result()
                        except (asyncio.TimeoutError, asyncio.CancelledError, Exception):  # noqa: BLE001
                            pass
                    _specs_task.add_done_callback(_stash_specs_cb)
                if _record_races:
                    _specs_task.add_done_callback(partial(self._record_phase1_race, partial_slot, "specs"))
                phase1_tasks.append(_specs_task)
                phase1_keys.append("specs")

            # I5.6 — price already started above (concurrent with the unified
            # search); add the running task here so its result-key position
            # (after specs) is unchanged. asyncio.gather awaits an already-running
            # task fine — it just collects the result.
            phase1_tasks.append(_price_task)
            phase1_keys.append("price")

            if include_reviews:
                # D2 Intervention 1: reviews moved from Phase 2 to Phase 1.
                # retailer_ratings is None here because shopping_items_cache is
                # populated DURING _get_price (Phase 1) so we can't pre-collect.
                # _get_reviews accepts None and skips retailer_ratings enrichment.
                phase1_tasks.append(asyncio.wait_for(
                    _timed_task("reviews", (
                        kb_serve.served(_kb["reviews"]) if _kb_full  # S81-18 H4
                        else self._get_reviews(
                            brand, name, variant, search_query, nocache,
                            category=category, retailer_ratings=None,
                            search_results=unified_search,
                        )
                    ), stage_timings),
                    timeout=_PHASE1_TIMEOUTS["reviews"],
                ))
                phase1_keys.append("reviews")

            # Bundle E S3 — image_url resolution runs in parallel with specs+price
            # +reviews. Tier 1.5 piggyback happens AFTER Phase 1 returns (because
            # the page-scrape image, when present, lives inside the price result
            # which we don't have yet). Here we kick off Tier 1 (Serper Images) +
            # Tier 3 (GPT) eagerly; the post-Phase1 piggyback short-circuit will
            # override with the FREE result when available. Net: piggyback hit
            # path costs zero extra wall (we discard the eager Tier 1/3 result),
            # piggyback miss path saves zero wall too (Tier 1/3 already running).
            if not _late:  # INC-I2a: ON, the image job runs outside the gather
                phase1_tasks.append(asyncio.wait_for(
                    _timed_task("image_url", kb_serve.served(_kb["image_url"]) if (_kb and _kb["image_url"]) else get_product_image_url(  # S81-18 H5
                        full_name, region=region,
                        page_scrape_image=None,  # piggyback evaluated post-Phase1 below
                        organic_results=(unified_search.get("organic", []) if unified_search else None),
                        # #21 — pass the full unified search so Tier 1.5b can read a
                        # FREE Knowledge-Graph/organic image (fragrance-placeholder
                        # fix; independent of the price-scrape + the Serper-Images
                        # budget). Falls back to Serper-Images/GPT when absent.
                        search_payload=unified_search,
                        # INC-I1 (ENABLE_IMAGE_RELEVANCE_GUARD, read per call): the identity
                        # for the picture-must-match guard; flag OFF or a camera product ->
                        # {} and the call is the base call.
                        **_image_relevance.relevance_kwargs(
                            brand, name, category, partial_slot, is_vision,
                            typed=_typed_image_text(product_info, full_name),
                        ),
                    ), stage_timings),
                    timeout=_PHASE1_TIMEOUTS["image_url"],
                ))
                phase1_keys.append("image_url")

            t1 = time.perf_counter() if stage_timings is not None else None
            phase1_results = await asyncio.gather(*phase1_tasks, return_exceptions=True)
        except BaseException:
            if _late_fut is not None:  # INC-I2a set site (2): the life closes
                if not _late_fut.done():
                    _late_fut.set_result(None)
                _late_state["open"] = False
            # L5.3 — orphan guard: a raise (e.g. unified search) or a cancel
            # (outer cap) in the pre-gather window, or a gather cancellation,
            # must not strand the speculative lever-1 price task. Cancel +
            # drain it, then re-raise so the caller's error/cancel semantics
            # are unchanged.
            await _cleanup_orphan_price_task()
            # Launch degradation fix (2026-07-06) — the hoisted specs task gets the
            # same orphan drain so a pre-gather raise never strands an in-flight GPT
            # specs call. No-op on the happy path / when include_specs is False.
            if _specs_task is not None and not _specs_task.done():
                _specs_task.cancel()
                try:
                    await _specs_task
                except (asyncio.CancelledError, Exception):  # noqa: BLE001
                    pass
            raise
        if stage_timings is not None:
            # phase1_wall_ms = gather wall (max of parallel tasks);
            # specs_ms / price_ms / reviews_ms / image_url_ms = per-task wall.
            stage_timings["phase1_wall_ms"] = round((time.perf_counter() - t1) * 1000, 1)
            for k in ("specs", "price", "reviews", "image_url"):
                stage_timings.setdefault(f"{k}_ms", 0.0)

        for i, key in enumerate(phase1_keys):
            if isinstance(phase1_results[i], asyncio.TimeoutError):
                # L2.6 — per-race timeout fired. Distinct WARNING (not ERROR)
                # because graceful degrade is the contracted behavior; the
                # missing field gets a None and downstream renderers + the
                # INSUFFICIENT_DATA validator decide whether the overall
                # comparison still ships.
                logger.warning(
                    "[L2.6] Phase 1 race timeout for %s (limit %.1fs)",
                    key, _PHASE1_TIMEOUTS.get(key, 0.0),
                )
                result[key] = self._price_fallback_on_miss(key, full_name, category)
            elif isinstance(phase1_results[i], Exception):
                # U8d R8: outside any except arm, so the Sentry hook cannot
                # match the gathered exception's text -- log its TYPE only.
                logger.error("Error fetching %s: %s", key, type(phase1_results[i]).__name__)
                result[key] = self._price_fallback_on_miss(key, full_name, category)
            else:
                result[key] = phase1_results[i]
        if _late:
            # INC-I2a: the job's result when already done, else None (the bind decides).
            _lt = _late_entry["task"]
            result["image_url"] = (
                _lt.result() if (_lt.done() and not _lt.cancelled() and _lt.exception() is None) else None
            )
        # S78-F8 (D3) -- the post-loop record: every race that ran, in phase1_keys
        # order; REPLACES the slot's eager entries (same classification). Additive:
        # the loop above is unchanged; flag OFF (or partial_slot None) writes nothing.
        if _record_races:
            _outcomes = getattr(self, "_phase1_race_outcomes", None)
            if not isinstance(_outcomes, dict):
                _outcomes = {}
                self._phase1_race_outcomes = _outcomes
            _outcomes[partial_slot] = {
                key: _phase1_race_outcome(phase1_results[i])
                for i, key in enumerate(phase1_keys)
            }

        # S3 L1.5 — record the real-vs-estimate price outcome for this product
        # (per-category /admin/costs gauge; the live counterpart to L4's eval
        # estimate-share). Fire-and-forget + fail-open; only counts when a price
        # was actually produced (None price = race timeout/error, not an
        # estimate decision, so it's excluded from the ratio).
        try:
            _settled_price = result.get("price")
            if isinstance(_settled_price, dict) and _settled_price.get("amount"):
                record_price_outcome(category, _settled_price.get("source_method"))
                # Task 1.6 — cache hit-rate observability: was this price served
                # from cache, and was it a genuine-BH price (the warmer win) vs a
                # freshly-scraped genuine price (a scrape spent)? Fail-open.
                _sm = (_settled_price.get("source_method") or "").lower()
                _is_genuine = (
                    _sm in _GENUINE_BH_SOURCE_METHODS
                    and "converted" not in _sm and "estimate" not in _sm
                )
                _from_cache = bool(_settled_price.get("_cached"))
                record_cache_observability(
                    cache_hit=_from_cache,
                    genuine_from_cache=_is_genuine and _from_cache,
                    genuine_fresh=_is_genuine and not _from_cache,
                )
        except Exception:  # noqa: BLE001 — metric must never break the response
            pass

        # L2.9 — emit a per-product source_trace record into the orchestrator
        # collector. Tier names are the labels the renderer surfaces; in the
        # absence of full per-tier hit/miss info we collapse to "race-fired
        # / race-yielded" pairs derived from result presence.
        try:
            tracker = getattr(self, "_source_trace", None)
            if tracker is not None:
                product_key = f"product_{len(tracker.get('products', []))}"
                per_product = {
                    "name": full_name,
                    "races": {},
                }
                for k in ("specs", "price", "reviews", "image_url"):
                    if k in phase1_keys or (k == "image_url" and _late):
                        wall_ms = 0
                        if stage_timings is not None:
                            wall_ms = int(stage_timings.get(f"{k}_ms", 0) or 0)
                        race_entry = {
                            "sources_tried": [k],
                            "sources_returned_value": ([k] if result.get(k) else []),
                            "wall_ms": wall_ms,
                        }
                        # F1.4 — annotate the price race with the Tier 1.5
                        # routing path (registry / legacy_fallback / official /
                        # tier1_5) + the registry source_weight, when an
                        # escalation candidate won the fan_out race for this
                        # product. Absent on Tier-1-only / estimated prices.
                        if k == "price":
                            route_rec = self._tier15_routes.get(full_name)
                            if route_rec:
                                race_entry["route"] = route_rec["route"]
                                race_entry["source_weight"] = route_rec["source_weight"]
                        per_product["races"][k if k != "image_url" else "image"] = race_entry
                tracker.setdefault("products", []).append(per_product)
        except Exception as e:
            logger.warning("[L2.9] source_trace record failed: %s", e)

        if result.get("price"):
            result["best_price"] = result["price"].get("amount")
            result["currency"] = result["price"].get("currency", "BHD")
            result["retailer"] = result["price"].get("retailer")
            # Bundle E S3 — Tier 1.5 piggyback override. If the price tier
            # already scraped a real product page and the page yielded an
            # og:image / JSON-LD image, prefer that over the Serper Images
            # / GPT result we kicked off in parallel. Page-scrape images
            # are FREE (already paid by the price scrape) AND usually
            # higher fidelity (real product hero shot vs Serper thumbnail).
            page_img = result["price"].get("image_url")
            if _late:
                # INC-I2a (R-2): ON, the override moves to the bind (the POST-swap price).
                _late_entry["price_phase1"] = result["price"]
                page_img = None
            # INC-I1 (ENABLE_IMAGE_RELEVANCE_GUARD, read per call, checked FIRST; ruling
            # I1-R14, text products only): under the guard an http (or non-string) page
            # image never replaces the cascade picture. Flag OFF: the branches below.
            if _image_relevance.guard_enabled() and not is_vision and not (
                isinstance(page_img, str) and page_img.strip().startswith("https://")
            ):
                page_img = None
            # D03 (ruling C4): flag ON, the override goes through
            # image_service._is_valid_image_url, so a page image on a banned
            # host (fimgs.net) never replaces the cascade result. Flag OFF:
            # the base inline test below, unchanged.
            # D08 (ENABLE_IMAGE_PIPELINE_V2, read per call, checked FIRST): the
            # page image replaces the cascade result only under the D08 image
            # policy (https, a public host, raster, never a DENY_HOSTS host,
            # first-party / a platform CDN / a brand domain), whichever producer
            # wrote it (the JSON-LD stamp or a cached Zyte seed); otherwise the
            # eager cascade image stands. Flag OFF: the two base branches below.
            if jsonld_widen.image_pipeline_v2_enabled():
                _d08_page_img = jsonld_widen.allowed_image_url(
                    page_img, result["price"].get("url"), OFFICIAL_BRAND_DOMAINS,
                )
                if _d08_page_img:
                    result["image_url"] = _d08_page_img
            elif data_guards_v2_enabled():
                if image_service._is_valid_image_url(page_img):
                    result["image_url"] = page_img.strip()
            elif page_img and isinstance(page_img, str) and (
                page_img.startswith("http://") or page_img.startswith("https://")
            ):
                result["image_url"] = page_img.strip()

        # INC-I2b B (ENABLE_SHOPPING_THUMB_IMAGE, read FIRST, per product; OWNER POLICY):
        # with no picture yet and no KB card image, a guarded Google Shopping thumbnail of
        # the items _get_price cached. L ON: the bind's last resort; OFF: no read here.
        if image_service.shopping_thumb_enabled() and not result.get("image_url") and not (
            _kb and _kb["image_url"]
        ):
            try:
                _thumb = image_service.shopping_thumbnail(
                    self._shopping_items_cache.get(
                        _shopping_cache_key_or(brand, name, variant, full_name)
                    ),
                    full_name,
                    partial_slot,
                    **_image_relevance.relevance_kwargs(
                        brand, name, category, partial_slot, is_vision,
                        typed=_typed_image_text(product_info, full_name),
                    ),
                )
            except Exception:  # noqa: BLE001 - a missing thumbnail, never a raise
                logger.info(
                    "IMG_SHOP thumb product=%s outcome=error candidates=0 reason=none",
                    partial_slot if partial_slot in (0, 1) else "-",
                )
                _thumb = None
            if _late:
                _late_entry["shop_thumb"] = _thumb
            elif _thumb:
                result["image_url"] = _thumb

        # Fact-check: verify spec citations
        if result.get("specs") and isinstance(result["specs"], dict):
            raw_specs = result["specs"]
            search_snippets = raw_specs.pop("_search_snippets", [])
            # #107 — prefer the citation-confidence map persisted with the
            # cached specs (flag ON); compute from the popped snippets on the
            # cold path / legacy entries. `.get`, never `.pop`, inside the
            # resolver: _clean_specs owns display-stripping and the enriched
            # re-cache still needs the key on the dict.
            citation_confidence = _resolve_citation_confidence(raw_specs, search_snippets)
            shopping_items = self._shopping_items_cache.get(
                _shopping_cache_key_or(brand, name, variant, full_name)
                if factcheck_shopping_key_enabled() else full_name, [])
            # #108 — full_name feeds the identity fence (flag ON); with the
            # flag OFF the extra argument is ignored, byte-identical.
            shopping_flags = cross_validate_specs_with_shopping(
                raw_specs, shopping_items, full_name
            )
            spec_confidence = {}
            for key in citation_confidence:
                if shopping_flags.get(key) == "verified":
                    spec_confidence[key] = "verified"
                else:
                    spec_confidence[key] = citation_confidence[key]
            result["_spec_confidence"] = spec_confidence

        if result.get("specs"):
            result["specs"] = self._clean_specs(result["specs"])

        # === Phase 2: verified rating + smart-fallback for missing critical specs ===
        # D2 Intervention 1: reviews moved to Phase 1. retailer_ratings is still
        # collected here (after Phase 1 populated shopping_items_cache via
        # _get_price) for downstream verify_review_sentiment + fact-check use.
        if factcheck_shopping_key_enabled():
            # W4-7 Part C — read the rows under the key _get_price wrote; the
            # rating identity string stays full_name.
            _fc_key = _shopping_cache_key_or(brand, name, variant, full_name)
            _fc_view = {full_name: self._shopping_items_cache.get(_fc_key, [])}
            retailer_ratings = collect_retailer_ratings(full_name, _fc_view)
        else:
            _fc_view = None
            retailer_ratings = collect_retailer_ratings(full_name, self._shopping_items_cache)

        # FANOUT-STARVE D7 (FS-R4) -- ENABLE_PHASE2_RESIDUAL_GUARD (default OFF, per
        # call): skip Phase 2 (the verified rating + the smart-fallback refill, up
        # to ~5 s) when the compare deadline both entries record on the instance is
        # closer than PHASE2_MIN_RESIDUAL_SECONDS (default 8.0), so the product
        # returns before the cap and the compare reaches post_gather / scoring /
        # verdict instead of a gather partial. Stated limit: under the flag that
        # product loses its verified rating and the refill for this request.
        # OFF: the deadline is never read and Phase 2 runs exactly as today.
        _phase2_skip = False
        if _flag_on("ENABLE_PHASE2_RESIDUAL_GUARD"):
            _deadline = getattr(self, "_compare_deadline", None)
            if _deadline is not None:
                _residual = _deadline - time.monotonic()
                if _residual < _phase2_min_residual_seconds():
                    _phase2_skip = True
                    self._phase2_skipped = True
                    logger.info(
                        "[L2.6] phase 2 skipped residual=%.1fs product=%d",
                        _residual, partial_slot if partial_slot is not None else 0,
                    )

        phase2_tasks = []
        phase2_keys = []

        # D2 Intervention 1: reviews moved to Phase 1. Phase 2 now only runs
        # verified rating + smart-fallback (Bucket A bug 3c) in parallel.
        # I5.6 lever-3 — cap the rating race at 4s. Previously UNCAPPED, unlike
        # its Phase-2 sibling _smart_fallback_extract (5s wait_for), so a slow
        # rating cascade (cold Serper Tier 1→2→3 + GPT fallback) could drag the
        # whole Phase-2 gather wall past budget. On timeout we return the benign
        # default rating dict (same shape as the rating_data default at the result
        # loop) — the existing loop then treats it as "no verified rating" and the
        # GPT-review-aggregate fallback (below) owns the value. Logged at info, not
        # error: a rating timeout is an expected graceful-degrade, not a failure.
        async def _rating_with_cap():
            try:
                return await asyncio.wait_for(
                    (self._get_verified_rating(full_name) if _fc_view is None
                     else self._get_verified_rating(full_name, cache_view=_fc_view)),
                    timeout=_PHASE2_RATING_TIMEOUT,
                )
            except asyncio.TimeoutError:
                logger.info(
                    "[RATING] cap %.1fs hit for %r — falling back to default "
                    "(GPT-review-aggregate path owns the rating)",
                    _PHASE2_RATING_TIMEOUT, full_name,
                )
                return {"rating": None, "review_count": None,
                        "rating_verified": False, "rating_source": None}

        if not _phase2_skip and not _kb_full:  # S81-18 H6: a full hit carries the card rating
            phase2_tasks.append(_timed_task("rating", _rating_with_cap(), stage_timings))
            phase2_keys.append("_rating_data")

        # Smart-fallback (Bucket A bug 3c): identify critical schema fields still
        # missing after primary extraction. Run a targeted Serper + small GPT
        # extract in parallel with Phase 2; max 6 fields per product, 5s cap.
        # D2 post-deploy tuning: bumped from [:2]/3s to [:6]/5s — Phase 2 wall
        # budget freed up after Intervention 1 moved reviews to Phase 1 (was
        # tight at 3s when reviews ran here too). [:6] covers electronics's
        # max critical-field count; live bench showed iPhone 17 occasionally
        # had 3 of 6 critical fields needing fill-in but the old [:2] cap
        # silently dropped the 3rd, producing flaky test_post_d2_per_category_
        # critical_fields_intact failures.
        from app.services.extraction_service import CRITICAL_SCHEMA_FIELDS
        # KEYSTONE FIX: `category` is already canonicalized at the top of
        # _fetch_product_data; re-normalize defensively so the critical-field
        # fallback cascade keys correctly even if a caller mutated it.
        critical_fields = CRITICAL_SCHEMA_FIELDS.get(canonicalize_category(category), [])
        specs_so_far = result.get("specs") or {}
        missing_critical = [
            f for f in critical_fields
            if specs_so_far.get(f) in (None, "", "N/A")
        ][:6]
        fallback_added = False
        if missing_critical and not _phase2_skip and not _kb_full:  # S81-18 H6
            phase2_tasks.append(_timed_task("smart_fallback", self._smart_fallback_extract(
                brand, name, variant, category, missing_critical,
            ), stage_timings))
            phase2_keys.append("_smart_fallback")
            fallback_added = True

        t2 = time.perf_counter() if stage_timings is not None else None
        phase2_results = await asyncio.gather(*phase2_tasks, return_exceptions=True)
        if stage_timings is not None:
            # phase2_wall_ms = gather wall (max of parallel tasks);
            # rating_ms / smart_fallback_ms = per-task wall (populated by _timed_task).
            stage_timings["phase2_wall_ms"] = round((time.perf_counter() - t2) * 1000, 1)
            stage_timings.setdefault("rating_ms", 0.0)
            if "_smart_fallback" in phase2_keys:
                stage_timings.setdefault("smart_fallback_ms", 0.0)

        # Apply smart-fallback results before the regular Phase 2 result loop,
        # so the rest of the function sees the fully-populated specs dict.
        # Live-bench hotfix: filter out fallback values that are themselves
        # literal "N/A" - GPT sometimes echoes the placeholder back instead
        # of returning null, which would noop-overwrite and stamp the wrong
        # _field_confidence marker. Treat "N/A" as no-knowledge from fallback.
        # #59 — tracks whether any fill stage actually changed the specs dict, so
        # the enriched result can be written back to the cache once at the end.
        _specs_enriched_by_fallback = False

        if fallback_added:
            fb_idx = phase2_keys.index("_smart_fallback")
            fb_result = phase2_results[fb_idx]
            if not isinstance(fb_result, Exception) and fb_result:
                result_specs = result.get("specs") or {}
                fc = result_specs.setdefault("_field_confidence", {})
                for field, value in fb_result.items():
                    if not value or value == "N/A":
                        continue
                    existing = result_specs.get(field)
                    if existing in (None, "", "N/A"):
                        result_specs[field] = value
                        fc[field] = "smart_fallback"
                        _specs_enriched_by_fallback = True
                result["specs"] = result_specs

        # Bundle C § 2f A.4.7 — Tier 2 fallback. Fires ONLY when Tier 1 +
        # smart-fallback left non-negotiable schema fields blank. 4s outer
        # wall cap (tier2_fill_non_negotiables handles per-field parallelism).
        # Stays inside STREAM_HARD_CAP_SECONDS=25 because Tier 2 fires only
        # when there's a real gap (most happy-path comparisons skip it
        # entirely — zero added wall).
        result_specs_now = result.get("specs") or {}
        t_tier2 = time.perf_counter() if stage_timings is not None else None
        # S78-TG -- the residual guard (flag OFF: the base call, unchanged).
        if _kb_full or self._tier_fill_residual_skip(  # S81-18 H6: skipped like the S78-TG skip
            "tier2", _TIER2_WALL_SECONDS, brand=brand, name=name, category=category,
            specs_so_far=result_specs_now, partial_slot=partial_slot,
        ):
            tier2_filled = {}
        else:
            tier2_filled = await tier2_fill_non_negotiables(
                brand=brand, name=name, variant=variant,
                category=category, specs_so_far=result_specs_now,
            )
        if stage_timings is not None:
            stage_timings["tier2_fallback_ms"] = round(
                (time.perf_counter() - t_tier2) * 1000, 1
            )
        if tier2_filled:
            fc = result_specs_now.setdefault("_field_confidence", {})
            for field, value in tier2_filled.items():
                existing = result_specs_now.get(field)
                if existing in (None, "", "N/A"):
                    result_specs_now[field] = value
                    fc[field] = "tier2_fallback"
                    _specs_enriched_by_fallback = True
            result["specs"] = result_specs_now

        # Bundle D A.4.8 — Tier 3 batched GPT-4o synthesis. Fires ONLY when
        # non-negotiable schema fields STILL blank after Tier 2. Single
        # gpt-4o call per product (vs Tier 2's per-field mini fan-out).
        # 3s outer wall cap. Skips entirely when nothing's missing — happy
        # path adds zero wall.
        t_tier3 = time.perf_counter() if stage_timings is not None else None
        # S78-TG -- the residual guard, re-read after Tier 2 (independent decision).
        if _kb_full or self._tier_fill_residual_skip(  # S81-18 H6: skipped like the S78-TG skip
            "tier3", _TIER3_WALL_SECONDS, brand=brand, name=name, category=category,
            specs_so_far=result_specs_now, partial_slot=partial_slot,
        ):
            tier3_filled = {}
        else:
            tier3_filled = await tier3_synthesize_non_negotiables(
                brand=brand, name=name, variant=variant,
                category=category, specs_so_far=result_specs_now,
            )
        if stage_timings is not None:
            stage_timings["tier3_synth_ms"] = round(
                (time.perf_counter() - t_tier3) * 1000, 1
            )
        if tier3_filled:
            fc = result_specs_now.setdefault("_field_confidence", {})
            for field, value in tier3_filled.items():
                existing = result_specs_now.get(field)
                if existing in (None, "", "N/A"):
                    result_specs_now[field] = value
                    fc[field] = "tier3_synthesis"
                    _specs_enriched_by_fallback = True
            result["specs"] = result_specs_now

        # #59 Half 2 — re-cache the ENRICHED specs.
        #
        # _get_specs writes the cache BEFORE returning, i.e. before any of the
        # three fill stages above run, and none of them wrote back. So the
        # degraded dict was what got cached, and the whole paid refill cascade
        # (smart-fallback + one Serper+GPT per Tier-2 field + a gpt-4o Tier-3
        # call) re-fired on EVERY warm comparison of that product for the full
        # 7-day specs TTL. Writing the filled dict here makes the refill a
        # once-per-TTL cost instead of a per-request one.
        #
        # Mirrors the _get_specs write exactly, including the L2 save, and
        # strips the transient keys that must never be persisted.
        # FY19: nor is their enriched copy (the refill ran over an empty-context base).
        if _specs_enriched_by_fallback and not unified_search_timed_out(unified_search):
            try:
                # #107 — extracted helper; strips the same three transient
                # keys as before and deliberately KEEPS
                # _spec_citation_confidence in the persisted dict.
                _enriched = _strip_transient_spec_keys(result.get("specs") or {})
                if _enriched and not _enriched.get("error"):
                    _specs_key = get_specs_cache_key(brand, name, variant)
                    await _cache_set_async(_specs_key, _enriched, SPECS_CACHE_TTL)
                    from app.services.product_data_service import save_specs
                    _fire_and_forget(
                        save_specs(_specs_key, brand, name, variant, category, _enriched),
                        label="save_specs.enriched",
                    )
            except Exception as _enrich_err:  # noqa: BLE001 — caching is best-effort
                logger.warning(
                    "[specs] enriched re-cache failed for %s %s: %r",
                    brand, name, _enrich_err,
                )

        rating_data = {"rating": None, "review_count": None, "rating_verified": False, "rating_source": None}
        for i, key in enumerate(phase2_keys):
            if key == "_smart_fallback":
                continue  # Handled in the smart-fallback merge block above
            if isinstance(phase2_results[i], Exception):
                # U8d R8: outside any except arm -- the TYPE only.
                logger.error("Error fetching %s: %s", key, type(phase2_results[i]).__name__)
                continue
            if key == "_rating_data":
                rating_data = phase2_results[i]

        # INC-X8 (ENABLE_PHASE2_CACHED_RATING, default OFF, the FIRST conjunct):
        # when the residual guard skipped Phase 2 for this product, give it the
        # rating its in-memory shopping rows already hold (no network, no LLM,
        # no await; the smart-fallback refill stays skipped). A KB full hit keeps
        # the card rating (S81-18 H6). OFF: the block is skipped, byte-identical.
        if _phase2_cached_rating_enabled() and _phase2_skip and not _kb_full:
            try:
                rating_data = _phase2_cached_rating(
                    full_name, self._shopping_items_cache if _fc_view is None else _fc_view)
                _x8_outcome = "hit" if rating_data.get("rating") else "miss"
            except Exception as _x8_err:  # noqa: BLE001 -- a rating must never break the product
                rating_data = {"rating": None, "review_count": None, "rating_verified": False, "rating_source": None}
                _x8_outcome = "error:" + type(_x8_err).__name__
            logger.info("[L2.6] phase 2 cached rating outcome=%s product=%d",
                        _x8_outcome, partial_slot if partial_slot is not None else 0)

        result["rating"] = rating_data.get("rating")
        result["review_count"] = rating_data.get("review_count")
        result["rating_verified"] = rating_data.get("rating_verified", False)
        result["rating_source"] = rating_data.get("rating_source")
        if _kb_full:  # S81-18 H6: the card's rating, after the rating_data block (GC-4 (a))
            result["rating"] = _kb["rating"]
            result["review_count"] = _kb["review_count"]

        # D08 (ENABLE_JSONLD_RATING, read per call, checked FIRST): rating
        # channel 1 = the Product node's own JSON-LD aggregateRating (stamped on
        # the price as _jsonld_facts.rating), only from a host whose persisted
        # robots record allows the page (jsonld_widen.rating_host_allowed via the
        # ROBOTS_ENTRY_LOOKUP seam, which answers nothing until D14). It is
        # always reported additively as `jsonld_rating` and fills ONLY an EMPTY
        # slot: a provider rating (the Serper tiers / consensus) is never
        # replaced (RULINGS_S81_G1 R-G1-2). The GPT review-aggregate estimate is
        # NOT promoted under the flag (an unknown rating stays unknown). Flag
        # OFF: the base fallback below, unchanged.
        if jsonld_widen.jsonld_rating_enabled():
            _d08_now = jsonld_widen._now()
            _d08_ch1 = jsonld_widen.channel1_rating(result.get("price"), _d08_now)
            if _d08_ch1:
                result["jsonld_rating"] = _d08_ch1
                if result.get("rating") is None:
                    result["rating"] = _d08_ch1["value"]
                    result["review_count"] = _d08_ch1["count"]
                    result["rating_verified"] = False
                    result["rating_source"] = jsonld_widen.channel1_rating_source(
                        _d08_ch1, _d08_now,
                    )
        else:
            # Fallback: use GPT-extracted average_rating (flagged rating_derived +
            # count nulled at source). Extracted to a module helper so the provenance
            # contract is unit-testable against the real code.
            _apply_gpt_review_aggregate_fallback(result)

        # Inject verified rating into reviews
        if result.get("reviews") and isinstance(result["reviews"], dict) and rating_data.get("rating"):
            result["reviews"]["verified_rating"] = {
                "rating": rating_data["rating"],
                "review_count": rating_data.get("review_count"),
                "source": rating_data.get("rating_source", {}).get("name"),
                "verified": rating_data.get("rating_verified", False),
            }

        if rating_data.get("expert_pros"):
            result["expert_pros"] = rating_data["expert_pros"]
        if rating_data.get("expert_cons"):
            result["expert_cons"] = rating_data["expert_cons"]

        # === Fact-checking ===
        if result.get("reviews") and isinstance(result["reviews"], dict):
            result["_review_verification"] = verify_review_sentiment(result["reviews"], retailer_ratings)
        else:
            result["_review_verification"] = {"sentiment_consistent": None, "gpt_rating": None, "serper_avg_rating": None, "deviation": None}

        shopping_items = self._shopping_items_cache.get(
            _shopping_cache_key_or(brand, name, variant, full_name)
            if factcheck_shopping_key_enabled() else full_name, [])
        result["_price_verification"] = verify_price(result.get("price"), shopping_items)
        if confidence_single_computation_enabled():
            # W4-7 Part B (R4) — the identity-matched listing count under the
            # _get_price key; popped by the builder before the wire (R5).
            _lc_key = _shopping_cache_key_or(brand, name, variant, full_name)
            result["_shopping_listing_count"] = _count_identity_matched_rows(
                _lc_key, self._shopping_items_cache.get(_lc_key) or [], region, category,
            )
            if _lc_key not in self._shopping_items_cache:
                # R25 — no pool captured for this product this request (a real
                # price-cache hit writes no rows; a partial never gets here): the
                # count is UNKNOWN, never 0 — the builder then passes today's
                # evidence for this product.
                result["_shopping_listing_count"] = None
            elif _lc_key in getattr(self, "_shopping_uncaptured_keys", ()):
                # R28 / R31a — no NON-EMPTY shopping pool was returned for this
                # product (an empty search whatever its cause, the supplements
                # `[]`): the count is unknown too, not 0.
                result.update(_shopping_listing_count=None)

        if result.get("reviews") and isinstance(result["reviews"], dict):
            result["reviews"] = clean_review_content(result["reviews"])

        # ITEM 1 — surface per-source retailer_quotes from REAL review material
        # (esp. fragrances, which previously emitted only consensus/highlights).
        # MUST run BEFORE clean_review_citations: the builder maps each highlight
        # back to its organic source via the still-intact [snippet_N] markers (the
        # citation cleaner replaces those markers in place). Zero extra API calls —
        # it reuses the unified_search organic the review extraction already
        # consumed. Ratings are NEVER fabricated (omitted unless real). Defensive
        # — never blocks the response.
        if result.get("reviews") and isinstance(result["reviews"], dict):
            try:
                quotes = build_retailer_quotes_from_reviews(
                    result["reviews"],
                    unified_search.get("organic", []) if unified_search else [],
                )
                if quotes:
                    result["reviews"]["retailer_quotes"] = quotes
            except Exception as _e:  # noqa: BLE001 — best-effort, never critical-path
                logger.warning("retailer_quotes build skipped: %s", _e)

        if result.get("reviews") and isinstance(result["reviews"], dict):
            result["reviews"] = clean_review_citations(
                result["reviews"],
                unified_search.get("organic", []) if unified_search else []
            )

        result["fact_check"] = build_fact_check(result)
        result["data_freshness"] = self._calculate_freshness(result)

        if stage_timings is not None:
            result["_stage_timings_ms"] = stage_timings

        return result

    async def _get_specs(
        self, brand: str, name: str, variant: Optional[str], category: str,
        search_query: str, nocache: bool = False, search_results: Optional[Dict] = None, drug_context: str = ""
    ) -> Dict[str, Any]:
        """Get specs with caching (L1: Redis, L2: DB)."""
        cache_key = get_specs_cache_key(brand, name, variant)
        cached = (await _cache_get_async(cache_key)) if not nocache else None
        if cached:
            cached["_cached"] = True
            return cached

        # L2: Check DB before API call
        if not nocache:
            from app.services.product_data_service import get_cached_specs
            db_specs = await get_cached_specs(cache_key)
            if db_specs:
                await _cache_set_async(cache_key, db_specs, SPECS_CACHE_TTL)
                db_specs["_cached"] = True
                db_specs["_cache_source"] = "db"
                return db_specs

        # UNIT D2 — consult the spec spine BEFORE the per-compare specs LLM
        # call. A hit is a set of fragrance facts a PREVIOUS, off-clock
        # extraction already cited from cached PDP prose (see
        # spec_spine_service): they do not change between comparisons, so
        # paying a completion to re-derive them every time is pure waste.
        # Flag OFF -> `spine_specs` is {} and the two call sites below are
        # byte-identical to main (no `skip_fields` kwarg, no merge).
        spine_specs = await _spine_specs_or_empty(brand, name, variant, category)

        if search_results is None:
            search_results = await search_web(f"{search_query} specifications features")
            self._track_serper_cost()

        search_context, raw_snippets = self._format_numbered_search_results(search_results)
        _extra = {"skip_fields": _spine_covered_fields(spine_specs)} if spine_specs else {}
        specs, usage = await extract_specs(
            brand, name, variant, category, search_context,
            drug_context=drug_context, **_extra,
        )
        self._track_gpt_cost(usage)

        # The spine value WINS over whatever the trimmed completion returned
        # for that field — the field was omitted from its prompt, so anything
        # it returned there is an unprompted guess, and the spine value is a
        # cited one. Never applied to an error dict: there is no spec sheet to
        # enrich, and the caller distinguishes the two by `error`.
        #
        # TWO CONSEQUENCES, both intended:
        #   * `verify_spec_citations` scores a `spec_spine` source as
        #     "unverified" (it is not a `snippet_N` of THIS request's digest).
        #     That is the honest label — the citation lives in the off-clock
        #     seed run, not in this request — and it is the same treatment
        #     `training` already gets. It cannot be mislabelled "verified".
        #   * the merged dict is what gets cached (L1 7d / L2 30d), so spine
        #     values survive in cache for that TTL after the flag is turned
        #     back off. Identical in shape to every other flag-behind-a-cache
        #     in this file; a purge is the immediate rollback if one is needed.
        if spine_specs and isinstance(specs, dict) and not specs.get("error"):
            specs.update(spine_specs)

        # Issue #107 (flag ON) — derive the citation-confidence map NOW,
        # against THIS extract's snippets, and persist it with the cached
        # specs. The snippets themselves are attached only after the cache
        # write below (deliberately: up to 3000 chars/product of transient
        # digest), so without this the citation layer is dead on every warm
        # hit. Flag OFF: no key computed or attached — byte-identical.
        if (
            spec_confidence_cache_enabled()
            and isinstance(specs, dict) and not specs.get("error")
        ):
            try:
                specs["_spec_citation_confidence"] = verify_spec_citations(
                    specs, raw_snippets
                )
            except Exception as _cc_err:  # noqa: BLE001 — never block specs
                logger.warning(
                    "[specs] citation-confidence derivation failed for %s %s: %r",
                    brand, name, _cc_err,
                )

        # FY19: specs extracted from a D5 timeout context are never cached (L1 / L2).
        if specs and not specs.get("error") and not unified_search_timed_out(search_results):
            await _cache_set_async(cache_key, specs, SPECS_CACHE_TTL)
            # Save to L2 DB (fire-and-forget — B0-B Item 4: wrapped per
            # audit convention 2026-05-22 so DB write exceptions WARNING-log
            # instead of silently disappearing).
            from app.services.product_data_service import save_specs
            _fire_and_forget(
                save_specs(cache_key, brand, name, variant, category, specs),
                label="save_specs",
            )

        specs["_search_snippets"] = raw_snippets
        specs["_cached"] = False
        return specs

    @staticmethod
    def _match_bh_organic_retailer(
        bh_organic: List[Dict[str, Any]],
        brand: str,
        name: str,
        full_name: str,
        known_supplement_retailers: set,
    ) -> Optional[Dict[str, str]]:
        """WS-2 CDE-2 — deterministic retailer attribution for a retailer-less
        supplement Tier-2 GPT price.

        Returns {"retailer", "url"} ONLY when a bh_organic item DETERMINISTICALLY
        ties to this product: its link domain is a known BH pharmacy / supplement
        retailer AND its title/snippet brand+name-token-matches the product. NO
        match → None (the price keeps its honest gpt_organic_extract label and
        pends). NEVER guesses a retailer.
        """
        if not bh_organic:
            return None
        # Tokens the matched snippet must contain (lowercased) — brand + the
        # significant name words. Drop short/noise tokens.
        def _tokens(text: str) -> set:
            return {
                w for w in re.findall(r"[a-z0-9]+", (text or "").lower())
                if len(w) >= 3
            }

        product_tokens = _tokens(f"{brand} {name}")
        if not product_tokens:
            return None
        brand_tokens = _tokens(brand)
        for item in bh_organic:
            link = item.get("link", "") or ""
            domain = urlparse(link).netloc.replace("www.", "")
            if not domain:
                continue
            # Domain must be a known BH pharmacy or supplement retailer.
            retailer_name = None
            if domain in PHARMACY_DOMAINS:
                retailer_name = PHARMACY_DOMAINS[domain]
            elif domain in known_supplement_retailers:
                retailer_name = domain.split(".")[0].capitalize()
            if not retailer_name:
                continue
            # Title/snippet must token-match the product: the brand AND at least
            # one significant non-brand name token must both appear.
            text_tokens = _tokens(
                f"{item.get('title', '')} {item.get('snippet', '')}"
            )
            brand_hit = bool(brand_tokens & text_tokens) if brand_tokens else True
            name_only = product_tokens - brand_tokens
            name_hit = bool(name_only & text_tokens) if name_only else False
            if brand_hit and name_hit:
                return {"retailer": retailer_name, "url": link}
        return None

    def _in_stock_hold_kwargs(
        self, full_name: str, category: str, price_limit: Optional[float], wave_start: float, remaining: float,
    ) -> Dict[str, Any]:
        """US IN-STOCK-FIRST (ENABLE_IN_STOCK_FIRST): the keywords that let the page race wait past an
        out-of-stock page. Off: {} (the call is today's). The box keeps the page found so far on the
        request, so a timeout that cuts the search in the last second still has it."""
        if price_limit is None:
            return {}
        until = min(wave_start + remaining - _ps_mod.IN_STOCK_BUDGET_MARGIN,
                    price_limit - _ps_mod.IN_STOCK_PRICE_MARGIN)
        deadline = getattr(self, "_compare_deadline", None)
        if deadline is not None:
            until = min(until, deadline - _phase2_min_residual_seconds() - _ps_mod.IN_STOCK_COMPARE_MARGIN)
        box: Dict[str, Any] = {}
        self.__dict__.setdefault("_held_pages", {})[full_name] = box
        return {"hold": {"until": until, "category": category, "box": box}}

    def _price_fallback_on_miss(self, key: str, full_name: str,
                                category: Optional[str] = None):
        """S3-genuine prod-hardening (Fix A) — when a Phase-1 race for `key`
        timed out / errored, surface a graceful fallback instead of bare None.

        For the PRICE key: return the parked converted_usd (stashed on self by
        _get_price BEFORE the slow render wave) if one exists — so a render-wave
        timeout that CANCELS _get_price still yields the real cited gl=us price,
        never None (the prod regression). For every other key: None as before
        (specs/reviews/image degrade to missing-data, unchanged).

        ENABLE_GENUINE_PRICE_PRIORITY (determinism item 1) — BEFORE the parked
        lookup, a COMPLETED showable GENUINE candidate retained in
        self._price_candidates (fan-wave retention + short-circuit seeds, both
        is_price_showable-gated at seed time) beats the parked converted:
        "never return converted when a genuine result was actually obtained".
        `category` (default None — legacy 2-arg callers unchanged) threads the
        orchestrator-resolved category into select_best's identity gate.
        """
        if key == "price":
            # INC-P2 P2R-11 (UNFLAGGED, log-only): the price race missed.
            _ps_mod.price_miss_note(full_name, "timed_out", family="race")
            if _genuine_priority_enabled():
                # Race-miss genuine recovery. DISPLAY-ONLY: no set_cached /
                # _save_price_to_db here (the cache_key is not reconstructible
                # in this scope, and a cancel-path write is exactly the
                # poisoning class PR#9 closed). select_best re-gates identity/
                # OOS/PDP-URL AND requires amount>0 — a sharafdg-style price=0
                # + in_stock=True hit can never count as a recoverable genuine
                # signal. RESIDUAL (documented, not fixed): candidates from a
                # fan wave cancelled MID-wave are lost inside
                # fan_out_price_lookup; the upstream reserve makes that rare.
                try:
                    cands = [
                        c.get("raw_data")
                        for c in self._price_candidates.get(full_name, [])
                        if isinstance(c, dict)
                        and isinstance(c.get("raw_data"), dict)
                    ]
                    genuine = [
                        c for c in cands
                        if (c.get("source_method") or "").lower()
                        in _GENUINE_BH_SOURCE_METHODS
                        and "converted" not in (c.get("source_method") or "")
                        and "estimate" not in (c.get("source_method") or "")
                    ]
                    best = (
                        select_best(genuine, full_name, category,
                                    stable_tiebreak=True)
                        if genuine else None
                    )
                    if best is not None:
                        best = dict(best)
                        best["_cached"] = False
                        logger.info(
                            "[PRICE] race miss for %s -> recovered COMPLETED "
                            "genuine %s (beats parked %s)",
                            full_name, best.get("source_method"),
                            (self._parked_price.get(full_name) or {}).get(
                                "source_method"),
                        )
                        _ps_mod.price_trace_note("recovered", id(best))
                        return best
                except Exception:  # noqa: BLE001 — recovery must never break the miss path
                    pass
            # US IN-STOCK-FIRST: the 15 s limit cut the search while an out-of-stock page was held. Today's
            # answer (that page, which the display gate pends) beats a parked converted price.
            held = (getattr(self, "_held_pages", {}).get(full_name) or {}).get("fan") or {}
            _found = (held.get("best") or {}).get("raw_data") or {}
            _park = (self._parked_price.get(full_name) or {}) if _found else {}
            # a genuine in-stock reseller hit of the same size (the same checks) beats a sold-out page
            _park_better = bool(_park) and _found.get("in_stock") is False and _ps_mod.in_stock_replaces(
                _found, {"source_method": _park.get("source_method"), "rank": 0, "raw_data": _park},
                full_name, category)
            if _found and not _park_better:
                _held = dict(held["best"]["raw_data"])
                _held["_cached"] = False
                logger.info("[PRICE] race miss with a held page, outcome=%s", held["hold"]["outcome"])
                return _held
            parked = self._parked_price.get(full_name)
            if parked and parked.get("amount"):
                logger.info(
                    "[PRICE] race miss for %s → returning parked %s price (never None)",
                    full_name, parked.get("source_method"),
                )
                _ps_mod.price_trace_note("parked", id(parked))
                return parked
            # WS-2 gate-fix (genuine-bh bundle) — DELIBERATELY return None here, NOT
            # a make_pending_price() dict. _phase1_completely_failed (the
            # INSUFFICIENT_DATA fake-winner guard) is `specs is None and price is
            # None` and treats a {amount:None} pending DICT as "poor-quality data,
            # proceed to scoring" — so returning a pending dict would defeat the
            # guard and let the all-MISSING_SCORE tie-break elect a fake product_0
            # winner when BOTH specs AND price genuinely timed out. The G1 "no raw
            # None/N/A" requirement is satisfied at the RENDER boundary instead:
            # the supplement branch's own {amount:None,...} terminal is already a
            # dict (response_builder pends it), and response_builder SIB-5 (WS-5)
            # normalizes any surviving bare None to the pending shape. Keep the
            # guard input honest = None.
        return None

    async def _get_price(
        self, brand: str, name: str, variant: Optional[str], region: str,
        search_query: str, nocache: bool = False, category: str = "other"
    ) -> Dict[str, Any]:
        """Get price with 3-tier strategy."""
        # Publish the orchestrator-resolved category for THIS task so every downstream
        # extractor (incl. the un-threaded render/page-scrape chain) resolves identity on the
        # right axes — closes the bare-compound/brand-omitted-line leak (coverage review R8 +
        # independent review). Per-task ContextVar → no cross-product contamination.
        set_resolved_price_category(category)
        # ENABLE_GENUINE_PRICE_PRIORITY (fix-ladder item 1) — per-call race
        # deadline. Computed from the SAME module constant the caller's Phase-1
        # wait_for uses (_PRICE_RACE_TIMEOUT: tests monkeypatch the attr; the
        # warmer raises it to 60 via the PRICE_RACE_TIMEOUT env at import), so
        # every _pre_reserve_remaining clamp below subtracts REAL elapsed time
        # from the REAL cancel deadline. The <1ms skew between the caller's
        # ensure_future kickoff and this coroutine's first run is absorbed by
        # the 0.5s clamp floor. Flag OFF → None → every clamp returns its
        # legacy cap unchanged (byte-identical).
        _race_deadline = (
            (time.monotonic() + _PRICE_RACE_TIMEOUT)
            if _genuine_priority_enabled() else None
        )
        # US IN-STOCK-FIRST (ENABLE_IN_STOCK_FIRST; each page reader reads the switch too): the clock for
        # the wait after an out-of-stock page was chosen. Off, or the exact price gate off: None, and
        # nothing changes.
        _in_stock_limit = (
            (time.monotonic() + _PRICE_RACE_TIMEOUT)
            if _ps_mod.in_stock_first_enabled() else None
        )
        if not validate_price_query(brand, name, region):
            return {"amount": 0, "currency": "BHD", "estimated": True, "source_method": "validation_rejected"}

        # Faithful-Results Task 1.4 — size-aware key so two SIZE/STORAGE variants
        # of the same product (iPhone 256GB vs 128GB, Aventus 50ml vs 100ml) get
        # DISTINCT cache keys and never pollute each other's slot. Falls back to
        # the legacy key (identical) when no size is present anywhere, so sizeless
        # products keep their warmed cache. `search_query` carries the size when
        # the parser left it out of name/variant (electronics fixture: storage in
        # specs, variant=None).
        cache_key = build_size_aware_price_cache_key(
            brand, name, variant, region, search_query, category=category
        )
        # INC-P2 P2R-11 (UNFLAGGED, log-only): name this task's miss-ledger product.
        # F2: the key is computed INSIDE the guard (a malformed identity, e.g. a
        # non-str variant, must never newly raise here).
        try:
            _ps_mod.price_trace_product(_shopping_cache_key(brand, name, variant))
        except Exception:  # noqa: BLE001 - a log-only note never fails the price task
            pass
        # INC-M1c-R (ORCH-M1CR-B, -C): the listings the twin guard refuses in this search, bound before the
        # first cache read (ENABLE_MATCH_TWIN_GUARDS; None while it is OFF).
        _m1cr_refusals = _ps_mod.m1cr_refusals_bind()
        # I5.1 — price-only cache-bust probe forces the price reads to miss so
        # the routing escalation re-runs deterministically (specs/reviews stay
        # warm — they gate on `nocache` in _fetch_product_data, not this flag).
        price_nocache = nocache or _price_cache_bust_enabled()
        cached = (await _cache_get_async(cache_key)) if not price_nocache else None
        if cached and not _cache_price_identity_ok(cached, brand, name, category, variant=variant,
                                                   site="l1", cache_key=cache_key):
            logger.info("[PRICE] cache-read identity revalidation dropped a poisoned "
                        "entry for %s %s — re-resolving", brand, name)
            cached = None
        if cached:
            cached["_cached"] = True
            _p2_cache_hit_line("l1", None, brand, name)
            return cached

        # L2: Check DB before tier cascade
        if not price_nocache:
            from app.services.product_data_service import (
                get_cached_price,
                _title_persist_enabled,
            )
            db_price = await get_cached_price(cache_key, region)
            if db_price and not _cache_price_identity_ok(db_price, brand, name, category, variant=variant,
                                                         site="l2", cache_key=cache_key):
                db_price = None
            if db_price:
                # Wave-2 B1.2 (chokepoint R8c) — an L2-DB hit is promoted into L1
                # Redis for the price TTL. Previously that promotion was gated ONLY
                # by the weak cache-read check (_cache_price_identity_ok). Now that
                # title/brand/in_stock round-trip (flag ON), re-run the STRONG
                # write gate should_cache_price before promoting a title-carrying
                # row — refuse the L1 promotion (but STILL SERVE this request, the
                # current behavior) when it fails. A title-LESS legacy row is
                # served but NOT promoted (nothing to re-verify). Flag OFF ->
                # byte-identical (unconditional promotion, as before).
                _promote = True
                if _title_persist_enabled():
                    _request_name = f"{brand} {name} {variant or ''}".strip()
                    if db_price.get("title"):
                        _promote = should_cache_price(
                            _request_name, db_price, category
                        )
                        if not _promote:
                            logger.info(
                                "[PRICE] L2->L1 promotion refused (should_cache_price "
                                "failed) for %s %s — serving without promoting",
                                brand, name,
                            )
                    else:
                        # Title-less legacy row: serve but do not promote an
                        # unverifiable identity into the shared L1 cache.
                        _promote = False
                        logger.info(
                            "[PRICE] L2->L1 promotion skipped (title-less legacy "
                            "row) for %s %s — serving without promoting",
                            brand, name,
                        )
                # Issue #57 — the L2 row's own age, stamped by get_cached_price
                # when ENABLE_L2_PROMOTION_REMAINING_TTL is ON (absent, so 0,
                # when it is OFF). Popped HERE, before the promotion branch, so
                # the dict this function returns is identical whether or not it
                # was promoted and the private transport key never escapes
                # `_get_price` in ANY flag state (public_price_view only strips
                # `_` keys when ENABLE_EXACT_PRICE_GATE is ON).
                _p2_l2_age_raw = (db_price.get("_l2_age_seconds")  # INC-P2: None = unknown age
                                  if isinstance(db_price, dict) else None)
                _l2_age = int(db_price.pop("_l2_age_seconds", 0) or 0)
                # INC-P2 P2R-6 (ENABLE_PRICE_NOT_LOST): a promoted L2 row carries the
                # time it was seen (its own age when known) into L1.
                if _ps_mod.price_not_lost_enabled():
                    _p2_stamp_seen_from_age(db_price, _p2_l2_age_raw)
                if _promote:
                    _ttl = price_cache_ttl(db_price)
                    if l2_promotion_remaining_ttl_enabled():
                        # Promote with what is LEFT of this row's window, not a
                        # fresh full one: get_cached_price already admitted a row
                        # aged up to the same window, so a full TTL here doubles
                        # the age a price can be served at.
                        _ttl = max(0, _ttl - _l2_age)
                        if _ttl <= 0:
                            # Nothing left to promote — serve this request from
                            # the row, but never write a zero/negative TTL.
                            _promote = False
                            logger.info(
                                "[PRICE] L2->L1 promotion skipped (row age %ss "
                                "exhausts its cache window) for %s %s — serving "
                                "without promoting", _l2_age, brand, name,
                            )
                    if _promote:
                        await _cache_set_async(cache_key, db_price, _ttl)
                db_price["_cached"] = True
                db_price["_cache_source"] = "db"
                _p2_cache_hit_line("l2", _p2_l2_age_raw, brand, name)
                return db_price

        # Task 1.3 — negative-cache for structural genuine-BH dead-ends. When a
        # PRIOR full resolution found no genuine BH source (luxury fragrance/
        # haircare/gadgets behind Cloudflare), a `nogenuine:{key}` sentinel holds
        # the last non-genuine result. Serve it directly + SKIP the expensive
        # Tier-1.5 scrape cascade — the free-tier-survival lever: never re-burn a
        # scrape on a known dead-end. Bypassed on nocache (forced refresh).
        if not price_nocache:
            # S77 REDIS-OFFLOOP: the sentinel read (and the stamped-domain meta
            # GETs below) leave the loop under ENABLE_PRICE_PATH_REDIS_OFFLOOP.
            neg = await run_redis_offloop(get_negative_cache, negative_cache_key(cache_key))
            if neg:
                # Codex re-review HIGH-3 (read-side invalidation) — a sentinel
                # written while a `mechanism="sitemap"` index was COLD carries the
                # stamped cold domains (`_sitemap_cold_domains`). If ANY of those
                # domains now has a BUILT index, the genuine PDP price is now
                # reachable, so DO NOT serve the stale 30d estimate — fall through to
                # the live cascade (which re-resolves to the genuine price + overwrites
                # the cache). Otherwise serve the sentinel as before. This re-resolves
                # the moment the cron warms the index even if the sentinel got the
                # FULL 30d TTL (cron OFF at write → transient_discovery was False).
                cold_domains = neg.get("_sitemap_cold_domains")
                if cold_domains and await run_redis_offloop(
                    sitemap_domains_now_built, cold_domains,
                ):
                    logger.info(
                        "[PRICE] negcache invalidated — sitemap index now built, "
                        "re-resolving for %s %s", brand, name,
                    )
                else:
                    neg = dict(neg)
                    # Codex re-review #3 MEDIUM — the `_sitemap_cold_domains`
                    # stamp is an INTERNAL read-side-invalidation marker; it must
                    # never reach the API price object. response_builder exposes
                    # the price dict RAW (`pd.get("price")`, :1388) and the
                    # underscore-strip at :441 is SPECS-ONLY, so pop the marker
                    # off the SERVED copy here (the COLD value Redis keeps is
                    # untouched — we copied above). `_cached`/`_cache_source`
                    # stay: they're the pre-existing cache-metadata convention.
                    neg.pop("_sitemap_cold_domains", None)
                    neg["_cached"] = True
                    neg["_cache_source"] = "negative"
                    logger.info(
                        "[PRICE] negative-cache hit (structural genuine-BH gap) for "
                        "%s %s — scrape cascade skipped", brand, name,
                    )
                    return neg

        region_info = GCC_REGIONS.get(region, GCC_REGIONS["bahrain"])
        currency = region_info["currency"]
        # M10 UNIT A3 — `full_name` IS THE SIZE-DISCRIMINATOR CARRIER. `variant`
        # is the parser's `size_or_count`, and folding it in here is the ONLY
        # way a compare-request size reaches rung 2 of
        # price_service._MULTIPLICITY_POLICY: this string becomes `product_name`
        # in fetch_page_price -> extract_price_from_html and then `query_name`
        # in extract_jsonld_price, which is what `extract_sizes_ml` reads to
        # pick the 50ml offer off a 30/50/75ml PDP. Dropping `variant` from
        # either branch is therefore a BEHAVIOUR change, not a tidy-up — every
        # multi-size page silently reverts to pending (CAPTURE_AMBIGUOUS_PRICE).
        # Pinned by tests/test_multiplicity_discriminator_policy.py block B,
        # which reproduces this assembly verbatim.
        full_name = _shopping_cache_key(brand, name, variant)

        # Zyte render-tier (2026-06-26) — OFF-CLOCK luxury-render path. Gated by
        # ENABLE_ZYTE_RENDER (default OFF → NEVER fires on the live request path, so
        # the slow Zyte browser render never touches the 15s price clock). The
        # off-clock seed (scripts/seed_zyte_luxury.py) runs this with the flag ON +
        # raised timeouts to render an Akamai-walled luxury store (sephora.me) for a
        # genuine BHD price and WRITE it to the SHARED cache; live requests then
        # serve that cached genuine price (cache-first at the top of this method).
        # FRAGRANCE/BEAUTY-scoped (the Zyte fils-fix assumes < 1000 BHD). On a hit:
        # cache + persist + return genuine. Reuses this method's parse + cache_key
        # so the seeded key is byte-identical to what a live compare reads.
        if (
            os.getenv("ENABLE_ZYTE_RENDER", "").strip().lower() in ("true", "1", "yes", "on")
            and category in ("fragrances", "makeup", "skincare", "haircare")
        ):
            try:
                from app.services.zyte_service import fetch_zyte_price, ZYTE_STORES
                for _zdomain in ZYTE_STORES:
                    _zp = await fetch_zyte_price(_zdomain, full_name, currency, category, brand=brand)
                    if _zp and _zp.get("amount", 0) > 0:
                        # Gate the off-clock Zyte write on the fail-closed identity check so an
                        # unverified/OOS/wrong-concentration luxury render can't poison the shared
                        # cache (coverage review D — was a raw set_cached bypass).
                        if should_cache_price(full_name, _zp, category):
                            # Issue #53 — bypass site 1 of 5: routed through the
                            # shared writer so a genuine Zyte render clears the
                            # key's `nogenuine:` sentinel too.
                            await self._cache_price_and_clear_sentinel(cache_key, _zp)
                            self._save_price_to_db(cache_key, brand, name, variant, region, _zp)
                        _zp["_cached"] = False
                        logger.info(
                            "[PRICE] Zyte render-tier genuine for %s: %.3f BHD via %s",
                            full_name, _zp["amount"], _zdomain,
                        )
                        return _zp
            except Exception as _e:  # noqa: BLE001 — render-tier is best-effort, never fatal
                logger.info("[PRICE] Zyte render-tier failed for %s: %s", full_name, _e)

        # CDE-4 (WS-3) — closure-local flag set True whenever an accuracy guard
        # (is_implausible_high_value_price / is_implausible_low_fragrance_price)
        # DROPS a real candidate this request. The Tier-3 estimate that follows is
        # then a TRANSIENT guard reject, NOT a structural genuine-BH dead-end — so
        # its negative-cache TTL is capped to 24h (not the 30d sentinel) so a
        # later-correct PDP isn't suppressed for 30 days. _finalize_fan_winner (a
        # nested closure) flips it via `nonlocal`.
        _guard_rejected_this_request = False
        # PC2 (ORCH-PC2-D (c)): a request-scoped record of bare-number refusals
        # at the front door (Tier-1 and the broader search pass it in). It is
        # non-empty only with ENABLE_SHOPPING_BARE_NUMBER_REFUSAL on and a refusal
        # fired; then the Tier-3 terminal writes NO sentinel, so the next request
        # reruns the cascade as it does today (a refused bare row must never
        # become a frozen no-price).
        _pc2_bare_refusals: List[int] = []
        # R4 (KPI Wave A, recon_cascade) — Serper-OUTAGE signal. True when EVERY
        # Tier-1.5 discovery result errored (a depleted/dead key makes search_web
        # return {"organic": [], "error": ...} on every tier), so "no genuine
        # found" this request is evidence of the OUTAGE, not of a structural gap
        # — the Tier-3 estimate's negcache TTL is capped to 24h like
        # guard_rejected, never the 30d freeze. A legitimately-empty discovery
        # WITHOUT error keys stays structural (30d).
        _discovery_degraded = False

        # WS-2 F1 (genuine-bh bundle) — ROUTING half of the supplement-misroute
        # fix. Trust a CONCRETE non-supplement LLM/catfix category; only consult
        # the name-keyword detector when the category is unresolved ("other"/None).
        # The OLD `(category=="supplements") or is_supplement_query(full_name)`
        # let any name containing a supplement substring (e.g. an electronics
        # "Iron …" power bank) wrongly route into the iHerb/pharmacy branch.
        is_supplement = (
            (category == "supplements")
            or (category in ("other", None) and is_supplement_query(full_name))
        )

        # WS2 (genuine-bh-latency bundle) — per-sub-stage price timing, gated on
        # DEBUG_STAGE_TIMINGS so it's a true no-op in prod. Attributes the
        # ~17-20s price_ms across serper_shopping / discovery+escalation /
        # fan_out so the latency-trim targets the proven-dominant sub-stage
        # (measure-before-optimize). Emitted as [PRICE_SUBSTAGE] INFO lines the
        # _frag_pipeline_trace.py harness captures.
        _ps_debug = _debug_timings_enabled()
        _ps_t0 = time.monotonic()
        _ps_last = _ps_t0

        def _ps_mark(stage: str) -> None:
            nonlocal _ps_last
            if not _ps_debug:
                return
            _now = time.monotonic()
            logger.info(
                "[PRICE_SUBSTAGE] %s stage=%s delta_ms=%.0f cum_ms=%.0f",
                full_name[:40], stage,
                (_now - _ps_last) * 1000, (_now - _ps_t0) * 1000,
            )
            _ps_last = _now

        # --- S3 #34 (cascade-parallelize) — SPECULATIVE discovery prefetch ---
        # ROOT CAUSE (prove-it-works, live prod): the price race serially ran
        # serper_shopping (~5.9s) THEN the discovery site: queries (~5s) THEN the
        # genuine-BH curl fan_out — so the fan_out didn't start until ~12-15s, and
        # in prod's slower RTT the 15s _PRICE_RACE_TIMEOUT cut it → parked
        # converted won instead of sharafdg/Lulu 244.99. FIX: fire the discovery
        # site: queries CONCURRENTLY with serper_shopping (they don't depend on
        # the shopping result) so they're ready when escalation reaches them —
        # the genuine curl fan_out starts ~6s instead of ~15s. Escalation fires
        # for ~all electronics (converted Tier-1), so this speculation is almost
        # always used; if Tier-1 short-circuits genuine OR escalation doesn't
        # fire, the tasks are CANCELLED below (no orphans — L5.3). This changes
        # WHEN discovery is fetched, NEVER the selection (the same results feed
        # the same _harvest/fan_out/_select_best).
        # S3 #34 BUDGET BOUND (team-lead gate, option b) — the speculative discovery
        # prefetch costs ~4 Serper calls, so it must only fire when it's actually
        # USED (escalation reaches the discovery cascade), not wasted by an earlier
        # short-circuit. The ORIGINAL gate skipped it whenever the category had ANY
        # Shopify/Algolia direct source, on the assumption those always short-circuit
        # before discovery. That assumption broke after the BH/GCC catalog build
        # (2026-06-25): grocery's Shopify sources are NICHE health/organic stores
        # (ibsouq/livewell/smartnutr/hmmba) that almost NEVER carry a mainstream item
        # like Nutella, and electronics GAINED Shopify rows (shopalmoayyed/sonyworld)
        # too — so a non-niche product never short-circuits on them, yet their mere
        # existence DISABLED the genuine-BH Lulu discovery prefetch, forcing it to run
        # SERIALLY after the ~6-12s shopping wait and time out under the 15s cap.
        # FIX (genuine-BH starvation, 2026-06-27): fire the discovery prefetch when
        # the category has bahrain-tier price sources reachable ONLY via the Serper
        # `site:` discovery cascade — plain page-scrape sources (mechanism "", e.g.
        # gcc.luluhypermarket.com / talabat) that are NOT a direct adapter, AS LONG AS
        # the category has NO Algolia source. The distinction matters:
        #   * Algolia (6thStreet/goldenscent) short-circuits on ANY genuine hit, so a
        #     category with an Algolia source CAN waste the ~4 prefetch Serper calls
        #     when Algolia carries the product — keep suppressing it there (preserves
        #     the pinned budget invariant; the dominant short-circuit case).
        #   * Shopify BH rows are almost all RESELLERS (asgharali, shopalmoayyed) +
        #     niche stores (ibsouq/livewell) — a reseller hit is PARKED, not short-
        #     circuited, so discovery runs anyway; and grocery's niche Shopify stores
        #     almost never carry a mainstream item (Nutella), so they never short-
        #     circuit either. Their mere existence must NOT disable the genuine-BH
        #     Lulu discovery prefetch (the bug: grocery + electronics both have such
        #     Shopify rows now, starving the Lulu curl under the 15s cap).
        # So: fire when (no Shopify AND no Algolia) [original] OR (no Algolia AND has
        # a discovery-only BH source). The discovery tasks are cancelled on any
        # genuine short-circuit, so this only MOVES the calls earlier (concurrent
        # with shopping) for the Shopify-reseller / discovery-only categories.
        _has_discovery_only_bh_sources = bool(
            _bahrain_discovery_only_sources(category)
        )
        _has_algolia = bool(get_algolia_sources_for_category(category))
        _pf_eligible = (
            not is_supplement and ENABLE_PAGE_SCRAPE
            and not _has_algolia
            and (
                not get_shopify_sources_for_category(category)
                or _has_discovery_only_bh_sources
            )
        )
        # INC-SLOW1 (ENABLE_EARLY_SITE_DISCOVERY, default OFF, read per call): an
        # Algolia store suppresses the speculative local site search above; in the
        # categories of _EARLY_SITE_DISCOVERY_CATEGORIES that also have Bahraini
        # shops reachable only through that search, the switch starts it with the
        # shopping stage and lists those shops first. Off: nothing below changes.
        _early_bh_q = ""
        _slow1_early = False  # INC-SLOW1: the switch started the local site search here
        _slow1_hold = False  # INC-SLOW1 (B1): ... and the escalation consumed it
        _slow1_not_before = 0.0  # INC-SLOW1 (B1): the later stages' earliest start
        if not _pf_eligible and _early_site_discovery(
            category, is_supplement, _has_algolia, _has_discovery_only_bh_sources,
        ):
            _pf_eligible = True
            _slow1_early = True
            _slow1_not_before = time.monotonic() + _PRICE_RACE_TIMEOUT
            _early_bh_q, _early_hosts, _early_only = _early_bahrain_site_query(
                full_name, category)
            logger.info(
                "[PRICE] early site discovery: category=%s hosts=%d discovery_only=%d",
                category, _early_hosts, _early_only,
            )
        _prefetched_discovery: List[Tuple[str, Any]] = []
        if _pf_eligible:
            _pf_official = get_official_domain(full_name)
            _pf_retailer_q = build_site_discovery_query(
                full_name, category, tier="global", limit=8) or full_name
            _pf_gcc_q = build_site_discovery_query(
                full_name, category, tier="gcc", limit=8) or full_name
            _pf_bh_q = build_site_discovery_query(
                full_name, category, tier="bahrain", limit=8)
            if _early_bh_q:  # INC-SLOW1: the shops reachable only through this search first
                _pf_bh_q = _early_bh_q
            if _pf_bh_q:
                _prefetched_discovery.append(
                    ("bahrain", asyncio.ensure_future(search_web(_pf_bh_q))))
            if _pf_official:
                _prefetched_discovery.append(
                    ("official", asyncio.ensure_future(
                        search_web(f"{full_name} site:{_pf_official}"))))
            _prefetched_discovery.append(
                ("authorized", asyncio.ensure_future(search_web(_pf_retailer_q))))
            _prefetched_discovery.append(
                ("gcc", asyncio.ensure_future(search_web(_pf_gcc_q))))

        def _cancel_prefetched_discovery():
            """Cancel the speculative discovery tasks (genuine short-circuit /
            no-escalation) so no orphan Serper calls survive. WS2 — also drops
            any still-pending speculative FREE direct fetches (Shopify/Algolia)
            so the same call site covers both speculations; consumed entries
            were already popped, so this only cancels what wasn't used."""
            for _t, _task in _prefetched_discovery:
                if not _task.done():
                    _task.cancel()
            _prefetched_discovery.clear()
            _cancel_prefetched_direct()

        # WS2 (genuine-bh-latency bundle) — speculative FREE genuine-BH direct
        # fetch, overlapped with the serper_shopping wait. The trace proved the
        # ~6s serper_shopping sub-stage dominates price_ms, and for Shopify/
        # Algolia categories (fragrances=alhajis, fashion=6thStreet) the genuine
        # BH price comes from these FREE direct sources (Shopify /products.json +
        # Algolia public index — ZERO Serper, zero render credits), which
        # currently run SERIAL *after* shopping. Kicking them off here overlaps
        # them with the 6s shopping wait so the genuine price is ready the moment
        # escalation reaches it. UNLIKE the Serper discovery prefetch above, these
        # cost nothing to speculate (no Serper) — so there's no budget downside to
        # firing them even on the rare query where escalation won't fire (the
        # cancel below just drops a couple of free HTTP GETs). The escalation block
        # consumes these via _prefetched_direct (instant await) or, if absent,
        # falls back to firing them inline (unchanged behaviour).
        _shopify_sources_pf = (
            get_shopify_sources_for_category(category) if not is_supplement else []
        )
        _algolia_sources_pf = (
            get_algolia_sources_for_category(category) if not is_supplement else []
        )
        # WS-3d (BH source-intelligence) — the bolo (sitemap) + nasser (json_api)
        # genuine-BHD storefront adapters. UNLIKE the Shopify/Algolia prefetch
        # above, these are DELIBERATELY NOT `not is_supplement`-gated: bolo and
        # nasser both COVER supplements (bolo=supplements/makeup/skincare,
        # nasser=supplements/skincare/makeup/haircare/fragrances), so the prefetch
        # FIRES on a supplement compare too (zero waste — cancelled on a miss).
        # CORRECTION (2026-06-27): the NON-supplement escalation block consumes
        # them via `_consume_adapter_prefetch()` (`_prefetched_direct["sitemap"/
        # "jsonapi"/...]`). The SUPPLEMENT branch does NOT call
        # `_consume_adapter_prefetch` — it has its own Stage-1/2/3 (iHerb →
        # pharmacy → page-scrape known retailers) and reaches bolo/nasser + the
        # catalog curl/JSON-LD supplement sources via Stage-3 page-scrape +
        # CDE-2 retailer attribution over the bahrain `known_supplement_retailers`
        # set (registry-derived; see Stage-3). A pre-run cancel just drops the
        # speculative $0 GETs. (The earlier note claiming a supplement Stage-1.5
        # consume of these futures was stale — no such consume exists.)
        _sitemap_sources_pf = get_sitemap_sources_for_category(category)
        _jsonapi_sources_pf = get_jsonapi_sources_for_category(category)
        # BH/GCC source-build (2026-06-25) — the 6 new $0 direct-fetch adapters.
        # Like the sitemap/jsonapi prefetch above, these are NOT `not is_supplement`-
        # gated (woo/salla/rest-json/etc. cover supplements too). They share a
        # uniform (domain, product_name, currency) shape, so one data-driven spec
        # list drives both the prefetch and the consume — no per-domain dispatch map
        # (each adapter resolves its own per-store config by domain internally) and
        # no six copy-pasted blocks. Empty until the Wave-D liveness gate promotes
        # catalog rows (the selectors return [] today → this whole block is inert).
        _new_adapter_specs = [
            (k, srcs, fn)
            for (k, srcs, fn) in (
                ("woo", get_woo_sources_for_category(category), fetch_woocommerce_store_api_price),
                ("salla", get_salla_sources_for_category(category), fetch_salla_api_price),
                ("occ", get_occ_sources_for_category(category), fetch_occ_rest_price),
                ("magento_gql", get_magento_gql_sources_for_category(category), fetch_magento_graphql_price),
                ("unbxd", get_unbxd_sources_for_category(category), fetch_unbxd_price),
                ("rest_json", get_restjson_sources_for_category(category), fetch_rest_json_price),
                # Wave C C3 — noon-BH ($0 search+PDP-confirm, genuine
                # page_scrape_jsonld BHD; ONE bounded K-capped literal source,
                # per-source _timeout_none like every sibling).
                ("noon", get_noon_sources_for_category(category), fetch_noon_price),
                # Launch coverage fix (2026-07-06) — the orphaned Shopify-shaped
                # gcc perfume-house rows (rasasistore/sa.ajmal/swissarabian/…)
                # routed through fetch_shopify_price ($0/Serper-FREE). Same
                # (domain, product_name, currency, resolved_category) call shape as
                # every other adapter below, so the shared prefetch+consume machinery
                # handles it with no special-casing: a gcc store yields converted_usd
                # → parked (never a genuine short-circuit) → surfaces at tier-7.
                # Empty (→ dropped by the `if srcs` filter) until the catalog loads
                # under ENABLE_BH_GCC_CATALOG_SOURCES → byte-identical flag-OFF.
                ("shopify_gcc", get_gcc_shopify_pagescrape_sources_for_category(category), fetch_shopify_price),
            )
            if srcs
        ]
        _prefetched_direct: Dict[str, Any] = {}
        if ENABLE_PAGE_SCRAPE and (
            _shopify_sources_pf or _algolia_sources_pf
            or _sitemap_sources_pf or _jsonapi_sources_pf
            or _new_adapter_specs
        ):
            if _shopify_sources_pf:
                _prefetched_direct["shopify"] = asyncio.ensure_future(
                    asyncio.gather(
                        *(
                            fetch_shopify_price(s.domain, full_name, currency, resolved_category=category)
                            for s in _shopify_sources_pf
                        ),
                        return_exceptions=True,
                    )
                )
            if _algolia_sources_pf:
                from app.services.algolia_service import fetch_algolia_price
                _prefetched_direct["algolia"] = asyncio.ensure_future(
                    asyncio.gather(
                        *(
                            fetch_algolia_price(s.domain, full_name, category)
                            for s in _algolia_sources_pf
                        ),
                        return_exceptions=True,
                    )
                )
            if _sitemap_sources_pf:
                # Each sitemap-mechanism source (bolo.bh, boutiqaat.com) resolves
                # its PDP via the Wave-2 sitemap index (a Redis read — NO crawl on
                # clock) then plain-curls the PDP for a genuine page_scrape_jsonld
                # BHD price. Dispatch by s.domain to the per-domain $0 adapter so
                # the source rows gate WHICH categories speculate WHICH storefront.
                # Codex HIGH-4 — PER-SOURCE timeout so a slow source (boutiqaat)
                # never discards a fast sibling's valid result (bolo). Each coro
                # is wrapped individually; the outer consume awaits the gather
                # WITHOUT a collapsing single wait_for.
                # Codex MEDIUM (re-review) — pre-filter to sources that map to a
                # real per-domain fetcher FIRST, then wrap each in a ZERO-ARG
                # FACTORY so the adapter coro is created LAZILY inside the
                # _timeout_none task body. If the gather is cancelled before a
                # task runs, the factory is never invoked → no orphan coroutine.
                _sm_domains = [
                    s.domain
                    for s in _sitemap_sources_pf
                    if _sitemap_price_fetchers().get(
                        (s.domain or "").replace("www.", "").strip().lower()
                    )
                ]
                _sm_coros = [
                    _timeout_none(
                        lambda d=d: _sitemap_fetch_coro(d, full_name, currency),
                        _ADAPTER_TIMEOUT,
                        label=f"sitemap:{d}",
                    )
                    for d in _sm_domains
                ]
                if _sm_coros:
                    _prefetched_direct["sitemap"] = asyncio.ensure_future(
                        asyncio.gather(*_sm_coros, return_exceptions=True)
                    )
            if _jsonapi_sources_pf:
                # nasserpharmacy.com — a single authenticated GET to its own JSON
                # search API → a genuine local_bhd BHD price. Per-source timeout
                # (Codex HIGH-4) so a slow nasser GET never collapses the gather.
                # Codex MEDIUM (re-review) — zero-arg FACTORY so the nasser coro
                # is created lazily inside the _timeout_none task (no orphan on a
                # pre-run gather cancel).
                _prefetched_direct["jsonapi"] = asyncio.ensure_future(
                    asyncio.gather(
                        *(
                            _timeout_none(
                                lambda: fetch_nasser_price(full_name, currency),
                                _ADAPTER_TIMEOUT,
                                label="jsonapi:nasserpharmacy.com",
                            )
                            for _ in _jsonapi_sources_pf
                        ),
                        return_exceptions=True,
                    )
                )

            # BH/GCC source-build — prefetch the 6 new $0 adapters (data-driven;
            # same per-source `_timeout_none` lazy-factory wrap as nasser/sitemap so
            # a slow source yields None without collapsing the gather, and no orphan
            # coro survives a pre-run cancel). One future per mechanism keyed by its
            # spec key; consumed in `_consume_adapter_prefetch` below.
            for _na_key, _na_srcs, _na_fn in _new_adapter_specs:
                _prefetched_direct[_na_key] = asyncio.ensure_future(
                    asyncio.gather(
                        *(
                            _timeout_none(
                                # thread the ORCHESTRATOR-RESOLVED category so the
                                # variant-add guard engages for queries the weak
                                # keyword inference would miss (bare "Magnesium")
                                # (coverage/independent review).
                                lambda s=s, fn=_na_fn: fn(s.domain, full_name, currency, resolved_category=category),
                                _ADAPTER_TIMEOUT,
                                label=f"{_na_key}:{s.domain}",
                            )
                            for s in _na_srcs
                        ),
                        return_exceptions=True,
                    )
                )

        def _cancel_prefetched_direct():
            """Cancel the speculative FREE direct fetches (genuine Tier-1 short-
            circuit / no-escalation) so no orphan HTTP GETs survive. No Serper
            budget impact — these are free /products.json + Algolia calls.

            Session 70 OAI_OBS R4.2: every entry also gets
            _retrieve_prefetch_outcome as a done-callback, so a cancelled
            gather's CancelledError is retrieved instead of reported as
            "_GatheringFuture exception was never retrieved" at GC once
            clear() drops the last reference. Nothing is awaited; which
            futures are cancelled, and when, is unchanged."""
            for _task in _prefetched_direct.values():
                if not _task.done():
                    _task.cancel()
                _task.add_done_callback(_retrieve_prefetch_outcome)
            _prefetched_direct.clear()

        try:
            async def _consume_adapter_prefetch() -> Optional[Dict[str, Any]]:
                """WS-3d — consume the bolo (sitemap) + nasser (json_api) speculative
            prefetches and return the best GENUINE BHD price dict, or None.

            Shared by the non-supplement escalation block AND the supplement
            Stage-1.5 (the same `_prefetched_direct` futures cover both, since the
            adapter selectors are NOT `not is_supplement`-gated). On a hit:
              - records the Tier-1.5 route + cancels the speculative discovery
                (no orphan Serper) like the Shopify/Algolia short-circuit,
              - seeds ALL observed adapter alternates into self._price_candidates
                so reconcile_pair_fairness can re-select to the pair's common
                comparable unit with ZERO new network,
              - caches + persists the winner.
            Returns the winner price dict (caller short-circuits) or None (the
            cascade continues). Inline-fires the adapters if the prefetch was
            skipped (ENABLE_PAGE_SCRAPE off / no sources at kickoff) so the path
            still works without the speculation. $0 — no Serper, no render."""
                if not (_sitemap_sources_pf or _jsonapi_sources_pf or _new_adapter_specs):
                    return None
                observed: List[Dict[str, Any]] = []
                # Codex HIGH-4 — generous OUTER bound (> per-source) purely as a
                # safety net so a misbehaving coro can't hang forever. The real
                # bounding is the PER-SOURCE `_timeout_none` wrap, so this outer bound
                # never collapses a fast source: each per-source timeout fires first
                # and yields its None, letting the gather complete with the fast hit.
                # Genuine-priority clamp (site C) — the family consumes below run
                # SEQUENTIALLY (sitemap → jsonapi → the _new_adapter_specs families
                # incl. Wave-C noon), so a bound computed ONCE cannot respect the
                # race deadline across up to 9 sequential waits (worst-case 9×12s).
                # A FRESH per-await closure re-derives the remaining budget each
                # time; flag-OFF it returns the legacy 12.0 at every site
                # (byte-identical). Per-source _timeout_none wraps are untouched.
                def _consume_bound() -> float:
                    return _pre_reserve_remaining(
                        _ADAPTER_TIMEOUT + 2.0, _race_deadline)
                # sitemap adapters (bolo + boutiqaat) — genuine page_scrape_jsonld.
                # R-W18 (W1-8c) — each family records the bound it actually
                # waited under (walrus at the call, so call order is unchanged)
                # so its CONSUME-BOUND drop line names it. Logging only.
                _sm_bound = 0.0
                try:
                    if "sitemap" in _prefetched_direct:
                        _sm = await asyncio.wait_for(
                            _prefetched_direct.pop("sitemap"), timeout=(_sm_bound := _consume_bound())
                        )
                    elif _sitemap_sources_pf and ENABLE_PAGE_SCRAPE:
                        # Per-source timeout wrap (Codex HIGH-4) — slow source → None,
                        # fast source survives. Codex MEDIUM (re-review) — pre-filter
                        # to mapped domains then LAZY factory (no orphan on cancel).
                        _sm_domains = [
                            s.domain
                            for s in _sitemap_sources_pf
                            if _sitemap_price_fetchers().get(
                                (s.domain or "").replace("www.", "").strip().lower()
                            )
                        ]
                        _sm_coros = [
                            _timeout_none(
                                lambda d=d: _sitemap_fetch_coro(d, full_name, currency),
                                _ADAPTER_TIMEOUT,
                                label=f"sitemap:{d}",
                            )
                            for d in _sm_domains
                        ]
                        _sm = await asyncio.wait_for(
                            asyncio.gather(*_sm_coros, return_exceptions=True),
                            timeout=(_sm_bound := _consume_bound()),
                        ) if _sm_coros else []
                    else:
                        _sm = []
                except asyncio.TimeoutError:
                    logger.info(f"[ADAPTER DROP] sitemap: CONSUME-BOUND after {_sm_bound:.2f}s")
                    _sm = []
                except Exception as _e:  # noqa: BLE001 — best-effort
                    logger.info(f"[PRICE] bolo adapter gather failed: {_e}")
                    _sm = []
                # nasser (json_api) — genuine local_bhd.
                _ja_bound = 0.0
                try:
                    if "jsonapi" in _prefetched_direct:
                        _ja = await asyncio.wait_for(
                            _prefetched_direct.pop("jsonapi"), timeout=(_ja_bound := _consume_bound())
                        )
                    elif _jsonapi_sources_pf and ENABLE_PAGE_SCRAPE:
                        # Per-source timeout wrap (Codex HIGH-4). Codex MEDIUM
                        # (re-review) — LAZY factory (no orphan on cancel).
                        _ja = await asyncio.wait_for(
                            asyncio.gather(
                                *(
                                    _timeout_none(
                                        lambda: fetch_nasser_price(full_name, currency),
                                        _ADAPTER_TIMEOUT,
                                        label="jsonapi:nasserpharmacy.com",
                                    )
                                    for _ in _jsonapi_sources_pf
                                ),
                                return_exceptions=True,
                            ),
                            timeout=(_ja_bound := _consume_bound()),
                        )
                    else:
                        _ja = []
                except asyncio.TimeoutError:
                    logger.info(f"[ADAPTER DROP] jsonapi: CONSUME-BOUND after {_ja_bound:.2f}s")
                    _ja = []
                except Exception as _e:  # noqa: BLE001 — best-effort
                    logger.info(f"[PRICE] nasser adapter gather failed: {_e}")
                    _ja = []
                for _r in list(_sm) + list(_ja):
                    if isinstance(_r, dict) and _r.get("amount") and _r["amount"] > 0:
                        observed.append(_r)
                # BH/GCC source-build — consume the 6 new $0 adapter prefetches (same
                # per-source-timeout + outer-bound shape as nasser/sitemap; each adapter
                # already stamped genuine-vs-converted by its response currency). Inline-
                # fire if the prefetch was skipped (ENABLE_PAGE_SCRAPE off at kickoff).
                for _na_key, _na_srcs, _na_fn in _new_adapter_specs:
                    _na_bound = 0.0
                    try:
                        if _na_key in _prefetched_direct:
                            _na_res = await asyncio.wait_for(
                                _prefetched_direct.pop(_na_key), timeout=(_na_bound := _consume_bound())
                            )
                        elif ENABLE_PAGE_SCRAPE and _na_srcs:
                            _na_res = await asyncio.wait_for(
                                asyncio.gather(
                                    *(
                                        _timeout_none(
                                            lambda s=s, fn=_na_fn: fn(s.domain, full_name, currency),
                                            _ADAPTER_TIMEOUT,
                                            label=f"{_na_key}:{s.domain}",
                                        )
                                        for s in _na_srcs
                                    ),
                                    return_exceptions=True,
                                ),
                                timeout=(_na_bound := _consume_bound()),
                            )
                        else:
                            _na_res = []
                    except asyncio.TimeoutError:
                        logger.info(f"[ADAPTER DROP] {_na_key}: CONSUME-BOUND after {_na_bound:.2f}s")
                        _na_res = []
                    except Exception as _e:  # noqa: BLE001 — best-effort
                        logger.info(f"[PRICE] {_na_key} adapter gather failed: {_e}")
                        _na_res = []
                    for _r in list(_na_res):
                        if isinstance(_r, dict) and _r.get("amount") and _r["amount"] > 0:
                            observed.append(_r)
                if not observed:
                    return None
                # GENUINE-ONLY SHORT-CIRCUIT (BH/GCC source-build correctness fix).
                # This consume SHORT-CIRCUITS the cascade (cancels the speculative
                # discovery), so it must fire ONLY on a GENUINE BH price — never a
                # converted one. The legacy adapters (nasser/bolo) only ever returned
                # genuine BHD, so `min(observed)` was safe; the new BH/GCC adapters
                # (woo/salla/occ/magento/unbxd/rest_json) can return a CONVERTED
                # gcc->BHD price (source_method "converted_usd"). A converted adapter
                # hit must NOT short-circuit over a genuine price the discovery/scrape
                # cascade would still find (CLAUDE.md "MOST AUTHORITATIVE not lowest").
                # So: short-circuit on the cheapest GENUINE adapter hit; if there is no
                # genuine hit, SEED the converted observations as candidates (so the
                # downstream selection can still prefer converted-over-estimate) but
                # return None — the cascade continues looking for genuine.
                genuine_observed = [
                    r for r in observed
                    if "converted" not in (r.get("source_method") or "")
                    and "estimate" not in (r.get("source_method") or "")
                ]
                if not genuine_observed:
                    # R5 (KPI Wave A, recon_cascade) — converted TERMINAL fallback. A
                    # converted-only yield must not short-circuit (a genuine price
                    # downstream still wins), but it IS a real cited GCC PDP price:
                    # park the best exact ∧ in-stock ∧ valid-PDP one (select_best —
                    # authority, never cheapest) into the existing converted_fallback/
                    # _parked_price plumbing so the §5 tier-7 fallback serves it
                    # instead of a Tier-3 estimate. Only fills an EMPTY park — a
                    # Tier-1 converted park (also a real cited price, and the Tier-2
                    # wrong-SKU anchor) is not displaced. Provenance stays the honest
                    # literal converted_usd the adapters stamped; SF-1 keeps it out of
                    # the negcache at the terminal. ROLLBACK GATING (Wave B review
                    # MED): the park runs ONLY under exact_gate_enabled() — flag-OFF,
                    # select_best degrades to min(amount) with zero identity/OOS/URL
                    # gating, so an unconditional park would serve+cache a wrong-SKU
                    # cheapest converted hit (a serving+write path the flag-OFF
                    # b207bfa baseline never had). ENABLE_EXACT_PRICE_GATE=false
                    # restores the legacy terminal exactly: seed + return None.
                    nonlocal converted_fallback
                    # PC1 PARK-KEEP-GENUINE: under ENABLE_PRICE_NOT_LOST a converted-only yield
                    # never replaces a genuine park on the request (switch OFF: _pc1_genuine_park
                    # is False before it reads any state, so this is main's two conditions).
                    if exact_gate_enabled() and converted_fallback is None and not self._pc1_genuine_park(full_name):
                        # INC-P2 P2-10: flag ON never parks an auction / marketplace
                        # seller (flag OFF: the same list object).
                        _conv_best = select_best(
                            _ps_mod.p2_filter_marketplace_rows(
                                [r for r in observed
                                 if "converted" in (r.get("source_method") or "")]),
                            full_name, category,
                        )
                        if _conv_best is not None:
                            converted_fallback = dict(_conv_best)
                            # Fix-A mirror — survives an outer wait_for cancel via
                            # _price_fallback_on_miss, like the Tier-1 park.
                            self._parked_price[full_name] = dict(_conv_best)
                    self._seed_shortcircuit_candidates(
                        full_name, kind="price_dicts", currency=currency,
                        price_dicts=observed,
                    )
                    return None
                # CORRECTNESS (Tier-2 cross-adapter) — pick the MOST AUTHORITATIVE genuine
                # adapter hit that is EXACT ∧ in-stock ∧ valid-URL, NEVER the cheapest
                # (the old min(amount) shipped a wrong-but-cheaper genuine SKU). select_best
                # re-applies the identity+axis gate across adapters; if NO genuine hit is
                # exact/in-stock/valid it returns None → don't short-circuit, seed the
                # observations and let the cascade keep looking (like the no-genuine case).
                best = select_best(
                    genuine_observed, full_name, category,
                    # Determinism item 1 — flag-ON, equal-authority cross-adapter
                    # ties resolve lexicographically instead of by arrival order.
                    # Flag-OFF passes False → the sort key is byte-identical.
                    stable_tiebreak=_genuine_priority_enabled(),
                )
                if best is None:
                    # NO-FAB (review H4) — genuine adapter hits EXISTED but every one was
                    # filtered (OOS / non-exact / listing-URL). That is a TRANSIENT gap
                    # (a sold-out exact PDP is back in hours), NOT a structural dead-end:
                    # flag guard_rejected so the downstream negative-cache uses the 24h
                    # transient TTL, never the 30-day structural freeze.
                    nonlocal _guard_rejected_this_request
                    _guard_rejected_this_request = True
                    self._seed_shortcircuit_candidates(
                        full_name, kind="price_dicts", currency=currency,
                        price_dicts=observed,
                    )
                    return None
                win_domain = str(best.get("retailer") or "").replace("www.", "").lower()
                self._tier15_routes[full_name] = {
                    "route": "bh_adapter_direct",
                    "source_weight": score_source(
                        best.get("url", "") or f"https://{win_domain}", category,
                    ),
                }
                record_tier15_attempt(category)
                record_tier15_hit(category, win_domain or None)
                # Genuine adapter short-circuit — cancel the speculative discovery
                # (no orphan Serper) like the official-Shopify / Algolia hits.
                _cancel_prefetched_discovery()
                # CDE-3 — seed ALL observed adapter alternates so the pair fairness
                # reconcile can re-select to the common comparable unit with no fetch.
                self._seed_shortcircuit_candidates(
                    full_name, kind="price_dicts", currency=currency,
                    price_dicts=observed,
                )
                # B6 — gate the genuine-TTL cache + DB write on the resolved identity
                # matching the request (the converted/page-scrape `best` does not pass
                # through select_best on every path).
                if should_cache_price(full_name, best, category):
                    # Issue #53 — bypass site 2 of 5 (BH adapter direct hit).
                    await self._cache_price_and_clear_sentinel(cache_key, best)
                    self._save_price_to_db(cache_key, brand, name, variant, region, best)
                else:
                    # INC-P2 P2R-4 (UNFLAGGED, log-only): why the write was refused.
                    _p2_cache_skip_line(full_name, best, category, "direct_hit")
                best["_cached"] = False
                logger.info(
                    "[PRICE] BH adapter direct hit for %s: %.3f %s via %s "
                    "(%s, zero Serper/render, genuine BHD)",
                    full_name, best["amount"], currency, win_domain,
                    best.get("source_method"),
                )
                return best

            # --- Tier 1: Direct Serper Shopping extraction ---
            shopping_region = None  # T2 — gl region the shopping items came from
            if is_supplement:
                search_results = {"shopping": [], "organic": []}
                shopping_items = []
                self._shopping_items_cache[full_name] = []
                if confidence_single_computation_enabled():
                    # W4-7 R28 — a synthetic pool: no shopping call was made.
                    _mark_shopping_pool_captured(self, full_name, False)
            else:
                if _race_deadline is not None:
                    # Genuine-priority clamp (site A) — never let the Tier-1
                    # shopping wall (serper's own httpx client caps at 15s;
                    # gl=bh/gl=us concurrent = ONE wall) eat the fan_out reserve;
                    # the 15.0 cap below equals that httpx ceiling, so the clamp
                    # only bites when the reserve would be blown.
                    # CONSEQUENCE (deliberate priority trade): a clamped call means
                    # NO parked converted + an empty shopping_items_cache (ratings
                    # Tier-1 degrades) — the INFO makes fire-rate measurable at
                    # live-tuning. Cost accounting (_track_serper_cost + the
                    # GL_FALLBACK_TRACE) stays OUTSIDE the try, unchanged.
                    try:
                        search_results = await asyncio.wait_for(
                            search_product_prices(search_query, region_info["code"]),
                            timeout=_pre_reserve_remaining(15.0, _race_deadline),
                        )
                    except asyncio.TimeoutError:
                        logger.info(
                            "[PRICE] genuine-priority: Tier-1 shopping clamped for %s",
                            full_name,
                        )
                        search_results = {
                            "shopping": [], "organic": [],
                            "shopping_region": "clamp_timeout",
                        }
                else:
                    search_results = await search_product_prices(search_query, region_info["code"])
                self._track_serper_cost()
                _ps_mark("serper_shopping")  # WS2 — includes gl=bh + (often) gl=us fallback
                shopping_items = search_results.get("shopping", [])
                self._shopping_items_cache[full_name] = shopping_items
                if confidence_single_computation_enabled():
                    # W4-7 R31a — captured iff the shopping list returned this
                    # request is NON-EMPTY. An empty list cannot say whether a
                    # search really ran (a failed / timed-out search, no key or
                    # budget, the clamp-timeout substitution all look like a
                    # real empty 200), so every empty pool is unknown.
                    _mark_shopping_pool_captured(
                        self, full_name,
                        bool(shopping_items),
                    )
                # Bundle C v1 hot-fix — always-on log of gl=us fallback activity.
                # Helps Ahmed/qa see in Railway logs WHY non-supplement queries
                # still hit estimated despite the A.3.3-fix-2 gl=us fallback.
                # Lightweight (1 line per product, INFO level) — no flag gate.
                shopping_region = search_results.get("shopping_region", "unknown")
                logger.info(
                    f"[GL_FALLBACK_TRACE] query={search_query!r} "
                    f"region={region_info['code']} shopping_region={shopping_region} "
                    f"items={len(shopping_items)} category={category}"
                )

            tier3_estimate = None
            # S3-genuine (Approach A, team-lead-approved 2026-06-14) — a CONVERTED_USD
            # Tier-1 price is PARKED here, not returned, so the genuine-BH curl tier
            # (Tier-1.5) runs and can WIN. §5 ordering: genuine-BH (tier 1-5) beats
            # converted_usd (tier-7). The parked converted price is the fallback ONLY
            # after BH curl+render miss (before the GPT estimate). A GENUINE Tier-1
            # price (local_bhd / page_scrape) still short-circuits below.
            converted_fallback = None

            price = extract_price_from_shopping(
                full_name, shopping_items, currency, shopping_region=shopping_region,
                category=category, bare_refusals=_pc2_bare_refusals,
            )
            if price and price.get("amount"):
                if price.get("retailer_score", 0) >= 1.0:
                    pass  # Official domain — skip sanity check
                elif is_high_value_query(full_name) and price.get("retailer_score", 0) < 1.0:
                    # S3-reopen T1 (team-lead Decision-F 2026-06-14) — the GPT
                    # estimate is the judge of NOTHING. The old code fetched the GPT
                    # training guess and NULLED this real Tier-1 price when it merely
                    # deviated from the guess (then the cascade fell to that same
                    # guess — a real price thrown away for an estimate). Now the gate
                    # is ABSOLUTE category plausibility: a plausible Tier-1 price is
                    # KEPT (a wrong guess is exactly why we don't let it veto a cited
                    # price); only a grossly-implausible amount (a mis-extracted
                    # installment / accessory / currency error) is dropped — and
                    # dropping it falls through to the BH scrape cascade, never
                    # promotes it. No estimate is fetched here just to veto.
                    if not is_price_plausible(_convert_to_bhd(price["amount"], currency), category) or is_implausible_high_value_price(full_name, _convert_to_bhd(price["amount"], currency)):
                        price = None
                        _guard_rejected_this_request = True  # CDE-4
                elif price.get("retailer_score", 0) < 1.0 and is_implausible_low_fragrance_price(
                    full_name, _convert_to_bhd(price["amount"], currency), price.get("title")
                ):
                    # #17 B1 — fragrance size-plausibility. A designer-fragrance
                    # Tier-1 listing whose converted price is implausibly LOW for its
                    # detected/expected size (a sample/decant — Ombré Leather 19.93
                    # BHD) is a wrong-product hit; drop it so the cascade falls to a
                    # genuine full-bottle scrape or an honest converted/estimated
                    # figure, never serves the sample as the real price.
                    price = None
                    _guard_rejected_this_request = True  # CDE-4
                if price and price.get("amount"):
                    price.pop("retailer_score", None)
                    # Approach A — PARK a CONVERTED_USD Tier-1 price; defer to the
                    # genuine-BH Tier-1.5 curl tier below. A genuine Tier-1 price
                    # (local_bhd / page_scrape / any non-converted) short-circuits now.
                    _tier1_is_listing_url = False
                    if _park_listing_url_tier1_enabled():
                        try:
                            from app.services.price_service import _is_listing_url
                            _t1_url = price.get("url") or ""
                            _tier1_is_listing_url = bool(_t1_url) and _is_listing_url(_t1_url)
                        except Exception:  # noqa: BLE001 — never break the cascade on a guard
                            _tier1_is_listing_url = False
                    if price.get("source_method") == "converted_usd":
                        converted_fallback = dict(price)
                        # Fix A — ALSO stash on self (survives an outer 15s wait_for
                        # cancel of this coroutine, unlike the local above). This is
                        # the EARLY stash, before the Tier-1.5 render wave that could
                        # time out — so the Phase-1 handler can return it, never None.
                        self._parked_price[full_name] = dict(price)
                    elif _tier1_is_listing_url:
                        # Local-house coverage (2026-07-08) — a GENUINE Tier-1 price on
                        # a Google-Shopping "local" LISTING url (ibp=oshop / prds=localA)
                        # is NON-showable at the display chokepoint, so short-circuiting
                        # on it GUARANTEES a price-pending AND blocks the real-PDP direct
                        # adapters (woo/shopify/algolia) that could serve a SHOWABLE
                        # genuine BHD price (the alibaksh/fragrancebh Lattafa/Rasasi/Al
                        # Haramain price was being hidden by a Google-Shopping local hit
                        # winning the race). Park it as the last-resort fallback (like a
                        # converted price) and let the cascade run; a direct-adapter PDP
                        # hit wins, else this parked price returns (still pends at
                        # display, same as the legacy path). Flag-gated (byte-identical
                        # when OFF — the genuine short-circuit below fires unchanged).
                        converted_fallback = dict(price)
                        self._parked_price[full_name] = dict(price)
                    else:
                        # Genuine Tier-1 short-circuit — the speculative discovery
                        # prefetch is not needed; cancel it (no orphan Serper calls).
                        _cancel_prefetched_discovery()
                        # CDE-3 — seed the FULL viable Tier-1 candidate set (every
                        # showable shopping item) so the pair-level fairness reconcile
                        # can re-select this product to the common comparable unit
                        # without a new fetch. A winner-only seed would be a no-op.
                        self._seed_shortcircuit_candidates(
                            full_name, kind="tier1_shopping", currency=currency,
                            shopping_region=shopping_region,
                        )
                        await self._persist_genuine_price(
                            cache_key, price, brand, name, variant, region, full_name, category)
                        price["_cached"] = False
                        return price

            # --- Tier 1.5: Page scraping cascade (confidence-driven, all categories) ---
            # L2.5 — replaced the legacy is_luxury_brand() gate with
            # _should_escalate_price_scrape(), which fires for any category
            # whenever Tier 1 confidence is low (no source, single weak source,
            # disagreement, or >40% deviation from training estimate). Tom Ford
            # still escalates; Xiaomi 14 with a bogus 20-BHD Tier-1 result now
            # also escalates instead of being blocked by the luxury gate.
            # Bundle E § Decision 8 — scatter-gather refactor. The 3 Serper
            # discovery queries (official → authorized → GCC retailers) run in
            # PARALLEL via asyncio.gather; the per-URL page-scrape attempts are
            # then RACED via fan_out_price_lookup, bounded by asyncio.wait_for(15s).
            tier1_sources: List[Dict[str, Any]] = []
            if price and price.get("amount"):
                tier1_sources.append({
                    "src": price.get("source_method") or "serper_shopping",
                    "amount": float(price["amount"]),
                    "retailer_score": float(price.get("retailer_score") or 0.0),
                })

            if ENABLE_PAGE_SCRAPE and _should_escalate_price_scrape(
                tier1_sources,
                training_estimate=(
                    float(tier3_estimate["amount"])
                    if tier3_estimate and tier3_estimate.get("amount")
                    else None
                ),
                brand=brand,
            ):
                _ps_mark("escalate_decision")  # WS2 — entering Tier 1.5 escalation
                scraping_mode = os.environ.get("SCRAPING_MODE", "hard")
                candidate_urls: List[Tuple[str, str]] = []

                # official_domain is needed by BOTH the Shopify authority gate (S3)
                # and the discovery below — compute it once, up front.
                official_domain = get_official_domain(full_name)

                # --- S3 L1.3: Shopify direct-discovery (FREE, real BHD) ---
                # The major BH retailers are JS-SPAs whose prices aren't in static
                # curl HTML (L1_DIAGNOSTIC_bh_scrapeability.md), but Shopify-platform
                # BH stores expose a static /products.json catalog with real BHD
                # prices — hit it DIRECTLY (zero Serper, zero render credits).
                #
                # S3 gate (authority): a Shopify hit SHORT-CIRCUITS only when its
                # domain IS the official/authoritative brand domain. The registry's
                # Shopify stores (asgharali, almoayyed) are RESELLERS — a reseller
                # hit must NOT pre-empt the official-brand discovery, and must not
                # auto-win on lowest price. So a reseller hit is parked as a
                # `shopify_fallback` and the normal discovery + ranked fan_out runs;
                # the fallback is only used if the fan_out yields nothing (a real BH
                # price still beats a GPT estimate).
                #
                # M2b gate (latency): the fetch is capped at 3s (was 8s) so it can
                # never push the pre-fan_out budget past the 15s _price_task cap's
                # ~3s headroom. M2a's negative-cache bounds a cold/dead store to
                # 1-2 fetches per domain / 30min, so the 3s tax is a rare first-cold
                # edge the fan_out's early-exit absorbs. The 3s wait_for cancels its
                # inner gather on timeout (self-contained — completes well before the
                # outer 15s cap, so no orphaned Shopify task survives L5's cancel).
                shopify_fallback = None
                shopify_sources = get_shopify_sources_for_category(category)
                if shopify_sources:
                    # WS2 — consume the speculative fetch fired concurrently with the
                    # serper_shopping call (instant await when it already finished
                    # during the ~6s shopping wait; the 3s cap is the SAME wall, now
                    # mostly overlapped). Fall back to firing inline if the prefetch
                    # was skipped (ENABLE_PAGE_SCRAPE off / no sources at kickoff).
                    # S77 RO2 — record the cap the consume waited under (walrus at
                    # the call, the R-W18 pattern) so the drop line names it.
                    # Logging only, unflagged.
                    _shop_bound = 0.0
                    try:
                        # Genuine-priority clamp (site B) — flag-OFF
                        # _pre_reserve_remaining returns the legacy 3.0 unchanged.
                        if "shopify" in _prefetched_direct:
                            shop_results = await asyncio.wait_for(
                                _prefetched_direct.pop("shopify"),
                                timeout=(_shop_bound := _pre_reserve_remaining(3.0, _race_deadline)),
                            )
                        else:
                            shop_results = await asyncio.wait_for(
                                asyncio.gather(
                                    *(
                                        fetch_shopify_price(s.domain, full_name, currency, resolved_category=category)
                                        for s in shopify_sources
                                    ),
                                    return_exceptions=True,
                                ),
                                timeout=(_shop_bound := _pre_reserve_remaining(3.0, _race_deadline)),
                            )
                    except asyncio.TimeoutError:
                        logger.info(f"[ADAPTER DROP] shopify: CONSUME-BOUND after {_shop_bound:.2f}s")
                        shop_results = []
                    except Exception as e:  # noqa: BLE001 — discovery is best-effort
                        logger.warning(f"[PRICE] Shopify discovery failed: {e}")
                        shop_results = []

                    # Lowest valid BHD among the trusted Shopify set (the product's
                    # actual in-catalog price). NOTE: "lowest" here is only WITHIN
                    # the Shopify set; S3 ensures it never out-ranks the official
                    # brand below.
                    shop_best = None
                    for r in shop_results:
                        if isinstance(r, dict) and r.get("amount") and r["amount"] > 0:
                            if shop_best is None or r["amount"] < shop_best["amount"]:
                                shop_best = r
                    if shop_best:
                        shop_best["source_method"] = shop_best.get(
                            "source_method", "shopify_json"
                        )
                        win_domain = str(
                            shop_best.get("retailer") or ""
                        ).replace("www.", "").lower()
                        off = (official_domain or "").replace("www.", "").lower()
                        is_official_shopify = bool(off) and (
                            win_domain == off or win_domain.endswith("." + off)
                            or off.endswith("." + win_domain)
                        )
                        if is_official_shopify:
                            # Authoritative (official brand store) → short-circuit.
                            self._tier15_routes[full_name] = {
                                "route": "shopify_direct",
                                "source_weight": score_source(
                                    shop_best.get("url", "") or f"https://{win_domain}",
                                    category,
                                ),
                            }
                            record_tier15_attempt(category)
                            record_tier15_hit(category, win_domain or None)
                            # Official-Shopify short-circuit — cancel the speculative
                            # discovery prefetch (no orphan Serper calls; L5.3).
                            _cancel_prefetched_discovery()
                            # CDE-3 — seed ALL parsed Shopify alternates (not just
                            # shop_best) so the pair fairness reconcile can re-select
                            # this product to the common comparable unit (a 50ml +
                            # 100ml both in the /products.json catalog) without a fetch.
                            self._seed_shortcircuit_candidates(
                                full_name, kind="price_dicts", currency=currency,
                                price_dicts=shop_results,
                            )
                            await self._persist_genuine_price(
                                cache_key, shop_best, brand, name, variant, region, full_name, category)
                            shop_best["_cached"] = False
                            logger.info(
                                "[PRICE] Shopify OFFICIAL-domain hit for %s: %.3f %s "
                                "via %s (zero Serper/render)",
                                full_name, shop_best["amount"], currency, win_domain,
                            )
                            return shop_best
                        # Reseller hit → park as fallback; let discovery+fan_out run.
                        shopify_fallback = shop_best
                        # INC-P2 P2-9 (ENABLE_PRICE_NOT_LOST): a genuine reseller hit is
                        # also parked on the request (ahead of a converted park) and
                        # seeded, so a race miss returns it.
                        self._p2_park_reseller(full_name, shop_best, shop_results, currency)
                        logger.info(
                            "[PRICE] Shopify reseller hit for %s parked as fallback: "
                            "%.3f %s via %s (ranked discovery still runs)",
                            full_name, shop_best["amount"], currency, win_domain,
                        )

                # --- S3 #21/#1: Tier-2 Algolia direct-query (FREE, real BHD) ---
                # Between the Shopify /products.json direct-fetch (above) and the
                # Serper site: discovery (below). Algolia-backed BH storefronts
                # (6thStreet today) expose genuine BHD via their PUBLIC search index —
                # query it DIRECTLY (zero Serper, zero render credits). A genuine
                # local_bhd hit is a real BH shelf price → short-circuit (like the
                # official-Shopify hit), it beats the discovery/GPT tiers below.
                # algolia_service strict-matches (rejects wrong-brand fuzz, the
                # iPhone16→14 class) + is content-safety gated internally + graceful-
                # None (never raises), so this never blocks the cascade.
                algolia_sources = get_algolia_sources_for_category(category)
                if algolia_sources:
                    from app.services.algolia_service import fetch_algolia_price
                    # WS2 — consume the speculative Algolia fetch overlapped with the
                    # serper_shopping wait (same as the Shopify path above). Inline
                    # fallback when the prefetch was skipped.
                    # S77 RO2 — the cap the consume waited under, for the drop line
                    # (walrus at the call; logging only, unflagged).
                    _alg_bound = 0.0
                    try:
                        # Genuine-priority clamp (site B) — flag-OFF the helper
                        # returns _ALGOLIA_TIER2_TIMEOUT (5.0) unchanged.
                        if "algolia" in _prefetched_direct:
                            algolia_results = await asyncio.wait_for(
                                _prefetched_direct.pop("algolia"),
                                timeout=(_alg_bound := _pre_reserve_remaining(
                                    _ALGOLIA_TIER2_TIMEOUT, _race_deadline)),
                            )
                        else:
                            algolia_results = await asyncio.wait_for(
                                asyncio.gather(
                                    *(
                                        fetch_algolia_price(s.domain, full_name, category)
                                        for s in algolia_sources
                                    ),
                                    return_exceptions=True,
                                ),
                                timeout=(_alg_bound := _pre_reserve_remaining(
                                    _ALGOLIA_TIER2_TIMEOUT, _race_deadline)),
                            )
                    except asyncio.TimeoutError:
                        logger.info(f"[ADAPTER DROP] algolia: CONSUME-BOUND after {_alg_bound:.2f}s")
                        algolia_results = []
                    except Exception as e:  # noqa: BLE001 — best-effort
                        logger.info(f"[PRICE] Algolia Tier-2 gather failed: {e}")
                        algolia_results = []
                    algolia_best = None
                    for r in algolia_results:
                        if isinstance(r, dict) and r.get("amount") and r["amount"] > 0:
                            # Wrong-scrape guard — skip an implausibly-low high-value hit
                            # (an accessory the keyword filter missed) so it can't win.
                            if is_implausible_high_value_price(full_name, r.get("amount")):
                                continue
                            if algolia_best is None or r["amount"] < algolia_best["amount"]:
                                algolia_best = r
                    if algolia_best:
                        algolia_best["source_method"] = algolia_best.get(
                            "source_method", "local_bhd"
                        )
                        win_domain = str(
                            algolia_best.get("retailer") or ""
                        ).replace("www.", "").lower()
                        self._tier15_routes[full_name] = {
                            "route": "algolia_direct",
                            "source_weight": score_source(
                                algolia_best.get("url", "") or f"https://{win_domain}",
                                category,
                            ),
                        }
                        record_tier15_attempt(category)
                        record_tier15_hit(category, win_domain or None)
                        # Algolia genuine short-circuit — cancel speculative prefetch.
                        _cancel_prefetched_discovery()
                        # CDE-3 — seed ALL parsed Algolia alternates (not just
                        # algolia_best) so the pair fairness reconcile can re-select
                        # this product to the common comparable unit without a fetch.
                        self._seed_shortcircuit_candidates(
                            full_name, kind="price_dicts", currency=currency,
                            price_dicts=algolia_results,
                        )
                        await self._persist_genuine_price(
                            cache_key, algolia_best, brand, name, variant, region, full_name, category)
                        algolia_best["_cached"] = False
                        logger.info(
                            "[PRICE] Algolia direct hit for %s: %.3f %s via %s "
                            "(zero Serper/render, genuine BHD)",
                            full_name, algolia_best["amount"], currency, win_domain,
                        )
                        return algolia_best

                # --- WS-3d: BH storefront adapters (bolo sitemap + nasser json_api) ---
                # Between the Shopify/Algolia direct-fetch (above) and the Serper site:
                # discovery (below). bolo.bh (sitemap-discovered PDP → curl JSON-LD) and
                # nasserpharmacy.com (own JSON search API) expose genuine BHD prices for
                # the beauty/grocery categories with no Shopify/Algolia coverage — query
                # them DIRECTLY (zero Serper, zero render). A genuine hit short-circuits
                # (it beats the discovery/GPT tiers below), exactly like the Algolia hit.
                _adapter_price = await _consume_adapter_prefetch()
                if _adapter_price:
                    return _adapter_price

                # --- Discovery: all queries fire concurrently ---
                # B.0 (Lane F1): a Bahrain-first `site:` discovery query leads the
                # cascade for non-luxury escalations, so Lulu/Sharaf DG/Carrefour BH
                # listings outrank a distant amazon.com result. Counterfeit safety
                # preserved: even with `site:louisvuitton.com`, Serper sometimes
                # returns off-domain marketplace links — every candidate is gated
                # post-fetch (registry-first `score_source >= 1.5`, legacy whitelist
                # fallback) before entering the pool. Dispatcher invariant #1.
                # (official_domain computed above for the S3 Shopify authority gate.)
                # I5.5 (Bundle B S2) — category-aware authorized/gcc discovery.
                # These were hard-coded FASHION/luxury strings (farfetch/ssense/
                # net-a-porter + ounass/bloomingdales/namshi) sent for EVERY
                # category — nonsense for an AC. Build them from the registry per
                # category instead: an AC now looks at noon/amazon.ae/sharafdg
                # (gcc electronics) + brand officials (global tier), while fashion
                # still gets ounass/bloomingdales/tryano (its own gcc tier).
                # Counterfeit safety unchanged — every candidate is still gated
                # post-fetch by score_source >= 1.5. Defensive fallback to the bare
                # product name keeps the discovery slot non-empty for any category
                # with no sources in a tier (noon/amazon.ae are all-category, so in
                # practice both tiers are always non-empty).
                # S3 #34 — USE the speculative discovery tasks fired concurrently
                # with serper_shopping at the top of _get_price (they're already
                # running/done, so awaiting them below is instant — the ~5s discovery
                # cost is now overlapped with the ~5.9s shopping, not serial after it).
                # Fall back to firing inline only if the prefetch was skipped (it
                # gates on the SAME not-supplement+ENABLE_PAGE_SCRAPE condition as
                # this escalation block, so in practice it's always populated here).
                # INC-SLOW1 (B1): the early tasks are handed to the harvest below.
                _slow1_hold = _slow1_early and bool(_prefetched_discovery)
                if _prefetched_discovery:
                    discovery_tasks = list(_prefetched_discovery)
                    _prefetched_discovery.clear()  # ownership transferred; don't cancel
                else:
                    retailer_query = build_site_discovery_query(
                        full_name, category, tier="global", limit=8
                    ) or full_name
                    gcc_query = build_site_discovery_query(
                        full_name, category, tier="gcc", limit=8
                    ) or full_name
                    bahrain_query = build_site_discovery_query(
                        full_name, category, tier="bahrain", limit=8
                    )
                    discovery_tasks = []
                    if bahrain_query:
                        discovery_tasks.append(("bahrain", search_web(bahrain_query)))
                    if official_domain:
                        discovery_tasks.append(
                            ("official", search_web(f"{full_name} site:{official_domain}"))
                        )
                    discovery_tasks.append(("authorized", search_web(retailer_query)))
                    discovery_tasks.append(("gcc", search_web(gcc_query)))

                results_by_tier = {}
                _disc_results = 0
                _disc_errored = 0
                try:
                    if _race_deadline is not None:
                        # Genuine-priority clamp (site D) — harvest via
                        # asyncio.wait, NOT a wait_for on the gather (that would
                        # cancel-and-lose COMPLETED tiers): a slow discovery tier
                        # is dropped while finished tiers are KEPT. The prefetched
                        # path stores FUTURES, the inline path raw COROUTINES —
                        # hence the iscoroutine wrap. _dtasks is order-aligned with
                        # discovery_tasks so the zip below pairs unchanged.
                        _dtasks = [
                            asyncio.ensure_future(c) if asyncio.iscoroutine(c) else c
                            for _, c in discovery_tasks
                        ]
                        _done, _pending = await asyncio.wait(
                            _dtasks,
                            timeout=_pre_reserve_remaining(8.0, _race_deadline),
                        )
                        for _p in _pending:
                            _p.cancel()
                        gathered = []
                        for _t in _dtasks:
                            if _t in _done:
                                try:
                                    _exc = _t.exception()
                                except asyncio.CancelledError:
                                    _exc = asyncio.TimeoutError()
                                gathered.append(
                                    _exc if _exc is not None else _t.result())
                            else:
                                # Clamped tier — same degraded shape a gather
                                # exception takes (counted by the loop below).
                                gathered.append(asyncio.TimeoutError())
                    else:
                        gathered = await asyncio.gather(
                            *(coro for _, coro in discovery_tasks),
                            return_exceptions=True,
                        )
                    for (tier_name, _), result in zip(discovery_tasks, gathered):
                        _disc_results += 1
                        if isinstance(result, Exception):
                            _disc_errored += 1
                            logger.warning(f"[PRICE] Tier 1.5 {tier_name}-discovery failed: {result}")
                            continue
                        # R4 — serper_service surfaces its own failure (HTTP non-200 /
                        # depleted key / no key) as an "error" key on an otherwise-empty
                        # result; count it so an outage is distinguishable from a
                        # legitimately-empty discovery.
                        if isinstance(result, dict) and result.get("error"):
                            _disc_errored += 1
                        self.api_calls += 1
                        self._track_cost_amount(0.001)
                        results_by_tier[tier_name] = result
                except Exception as e:
                    # gather itself failed (very unlikely with return_exceptions=True)
                    # — discovery produced NOTHING this request; treat as degraded.
                    logger.warning(f"[PRICE] Tier 1.5 parallel discovery failed: {e}")
                    _discovery_degraded = True
                # R4 — ALL discovery tiers errored ⇒ the cascade below runs BLIND this
                # request; its Tier-3 estimate must not 30d-freeze the outage.
                if _disc_results and _disc_errored == _disc_results:
                    _discovery_degraded = True

                # Build candidate_urls in priority order:
                # bahrain (registry) → official → authorized → gcc.
                # Registry-first gate with legacy-whitelist fallback lives in
                # _harvest_candidate_urls; `harvested` carries route + source_weight
                # for the source_trace record (F1.4).
                harvested = _harvest_candidate_urls(
                    results_by_tier, official_domain, category, query_name=full_name
                )
                candidate_urls = [(link, label) for link, label, _route, _w in harvested]

                # S3 electronics-authority (prong b3 HYBRID) — LAZY per-retailer PDP
                # backfill. ONLY fires when the combined query + sitelink-harvest
                # reached ZERO genuine-BH PDP (else $0). Recovers sharafdg/microless's
                # base PDP that Serper ranks behind a search page / buries vs SA/OM
                # noise (prod-verify: iPhone 15 sharafdg 244.99 unreachable otherwise).
                # Electronics-scoped — that's the category with the genuine-BH-PDP miss.
                if category == "electronics":
                    if _race_deadline is not None:
                        # Genuine-priority clamp (site D) — the lazy backfill adds
                        # up to 2 more serper calls; never let it eat the reserve.
                        try:
                            _backfill = await asyncio.wait_for(
                                _lazy_bh_pdp_backfill(harvested, full_name, category),
                                timeout=_pre_reserve_remaining(4.0, _race_deadline),
                            )
                        except asyncio.TimeoutError:
                            _backfill = []
                    else:
                        _backfill = await _lazy_bh_pdp_backfill(harvested, full_name, category)
                    if _backfill:
                        self.api_calls += len(_LAZY_BACKFILL_DOMAINS)
                        self._track_cost_amount(0.001 * len(_LAZY_BACKFILL_DOMAINS))
                        harvested = list(harvested) + _backfill
                        # PREPEND backfilled genuine-BH PDPs so they lead the pool.
                        candidate_urls = (
                            [(link, label) for link, label, _r, _w in _backfill]
                            + candidate_urls
                        )

                # B5 (organic PDP harvest, Ahmed-requested widening) — mine the
                # ALREADY-FETCHED discovery organic results for BH/GCC retail PDPs
                # the per-tier windows dropped (live capture: bahrain.ounass.com
                # organic carries structured BHD extras while shopping gl=bh is 0
                # items) and APPEND them (deduped, capped at 4) to the pool. Runs
                # AFTER the electronics backfill so the backfill's zero-genuine-PDP
                # trigger is unchanged; purely additive — the fan_out gates (JSON-LD
                # + exact-identity + availability) verify each on the real PDP.
                # Zero extra Serper calls. Flag ENABLE_ORGANIC_PDP_HARVEST (default
                # ON); OFF → candidate_urls byte-identical to the pool above.
                candidate_urls, harvested = _merge_organic_pdp_harvest(
                    candidate_urls, harvested, results_by_tier, category, full_name
                )

                # S3-genuine — the curl-SEARCH-URL injector (build_direct_bh_candidates)
                # was REMOVED 2026-06-14. Team-lead live probe (WRINKLE 2) + our own
                # captures: the BH retailers' SEARCH pages are JS-rendered (gcc.lulu
                # /en-bh/search/?q= → 404; sharafdg ?s= → 0 JSON-LD/itemprop, PDP links
                # are noise). So a curl-only search→PDP path can't reach the PDPs.
                # PDP DISCOVERY for these non-Shopify retailers is the Serper `site:`
                # query above (locale-filtered to BH); the genuine BH price is then
                # produced by the curl wave below curling the discovered PDP + the
                # JSON-LD/microdata/OG extractor. Serper-independence = Shopify
                # /products.json (works) + a future Firecrawl-render-search (deferred,
                # budget-gated per Ahmed).

                # --- Race: fan_out_price_lookup runs all per-URL scrapers in
                # parallel, cancels pending tasks when 2 sources confirm within
                # 5% (or rank≥85 lands), returns the highest-ranked candidate.
                # Bounded by asyncio.wait_for(timeout=12s) — Cloudflare-protected
                # scrapes (e.g. ssense.com via Scrape.do) can blow 20+s and have
                # to fall through to Tier 2 to honor the per-product wall budget.
                # I5.7 (Bundle B S2, Decision D pre-authorized): tightened 15s→12s.
                # The race already early-exits on 2-source-confirm / rank≥85, so the
                # cap only bites the slow-scraper tail; trimming 3s off that tail is
                # pure wall improvement. Escalation TRIGGERING
                # (_should_escalate_price_scrape above) is UNCHANGED. ---
                if candidate_urls:
                    # F1.6 — count one Tier 1.5 escalation attempt (fail-open).
                    record_tier15_attempt(category)

                    async def _finalize_fan_winner(fan_result):
                        """Stamp + route-record + cache a fan_out winner; returns the
                    winning_price dict or None. Shared by the curl + render waves.
                    #115 — async so the _persist_genuine_price Redis write can go
                    through the offload dispatch; flag OFF stays inline."""
                        nonlocal _guard_rejected_this_request  # CDE-4
                        best = fan_result.get("best")
                        if not (best and best.get("raw_data") and best["raw_data"].get("amount")):
                            return None
                        winning_price = best["raw_data"]
                        # US IN-STOCK-FIRST: a Shopify reseller hit this search already found takes the
                        # place of an out-of-stock page if it says it is in stock and passes the same checks.
                        _reseller_used = False
                        if (_in_stock_limit is not None and winning_price.get("in_stock") is False
                                and shopify_fallback and _ps_mod._passes_price_floors(full_name, winning_price)):
                            _hit = {
                                "value": shopify_fallback.get("amount"),
                                "source_method": shopify_fallback.get("source_method") or "shopify_json",
                                "rank": 0,
                                "raw_data": dict(shopify_fallback),
                            }
                            if _ps_mod.in_stock_replaces(winning_price, _hit, full_name, category):
                                best, winning_price, _reseller_used = _hit, _hit["raw_data"], True
                                if fan_result.get("hold"):
                                    fan_result["hold"]["outcome"] = "reseller"
                        # #51(a) — flag OFF this IS best.get("source_method",
                        # "page_scrape"); flag ON an honest converted label on
                        # raw_data survives the rank-name clobber, so
                        # _persist_genuine_price below can't bank a converted
                        # figure at the 7d genuine TTL.
                        winning_price["source_method"] = _fan_winner_source_method(best)
                        # Wrong-scrape guard (no wrong scrapes) — a fan_out curl can land
                        # on an accessory PDP (a "Galaxy S24" case at 11.9 BHD) the
                        # is_accessory keyword filter missed. Reject an implausibly-low
                        # high-value price so the cascade falls through to an honest
                        # converted/estimated figure instead of caching a wrong "genuine".
                        if is_implausible_high_value_price(full_name, winning_price.get("amount")):
                            logger.info(
                                "[PRICE] fan_out winner %.3f for %s rejected as implausible "
                                "high-value (accessory/wrong-product?) — falling through",
                                winning_price.get("amount") or 0.0, full_name,
                            )
                            _guard_rejected_this_request = True  # CDE-4
                            return None
                        # #17 B1 — fragrance size-plausibility. A genuine-BH scrape can
                        # land on a sample/decant PDP (a designer fragrance priced far
                        # below its full-bottle floor for the detected size). Reject it
                        # so a sample is never cached as the genuine full-bottle price.
                        if is_implausible_low_fragrance_price(
                            full_name, winning_price.get("amount"), winning_price.get("title")
                        ):
                            logger.info(
                                "[PRICE] fan_out winner %.3f for %s rejected as implausible "
                                "low fragrance (sample/decant/wrong-SKU?) — falling through",
                                winning_price.get("amount") or 0.0, full_name,
                            )
                            _guard_rejected_this_request = True  # CDE-4
                            return None
                        win_domain = str(winning_price.get("retailer") or "").replace("www.", "").lower()
                        for _link, _label, _route, _weight in harvested:
                            if _label.lower() == win_domain or win_domain.endswith("." + _label.lower()) or _label.lower().endswith("." + win_domain):
                                self._tier15_routes[full_name] = {"route": _route, "source_weight": _weight}
                                break
                        else:
                            self._tier15_routes[full_name] = {
                                "route": "tier1_5",
                                "source_weight": score_source(
                                    winning_price.get("url", "") or f"https://{win_domain}", category
                                ),
                            }
                        if _reseller_used:  # recorded as today's reseller fallback is
                            self._tier15_routes[full_name] = {
                                "route": "shopify_fallback",
                                "source_weight": score_source(
                                    winning_price.get("url", "") or f"https://{win_domain}", category),
                            }
                        record_tier15_hit(category, win_domain or None)
                        await self._persist_genuine_price(
                            cache_key, winning_price, brand, name, variant, region, full_name, category)
                        winning_price["_cached"] = False
                        if fan_result.get("cancelled_count", 0) > 0:
                            logger.info(
                                "[PRICE] fan_out cancelled %d pending scrapers after confirmation (elapsed=%.2fs)",
                                fan_result["cancelled_count"], fan_result.get("elapsed_seconds", 0.0),
                            )
                        return winning_price

                    # S3-genuine Approach A part 2 — TWO-WAVE budget split. Run the
                    # FREE curl wave FIRST (early-exit on a plausible genuine price);
                    # the paid Firecrawl/Scrape.do RENDER wave fires ONLY if the curl
                    # wave misses (Ahmed: render not fired every escalation). This
                    # also trims wall — most BH PDPs (sharafdg/extra/gcc.lulu/microless)
                    # are curl-extractable, so the render wave rarely runs.
                    #
                    # I5.7 wall-cap invariant preserved: the TWO waves SHARE a single
                    # 12s deadline (curl gets up to 12s; render gets the REMAINDER),
                    # so the total Tier-1.5 scrape time stays <= the 12s the single
                    # fan_out had — it never exceeds the 15s outer _PHASE1_TIMEOUTS
                    # ["price"] cap.
                    #
                    # WS3/D5 (genuine-bh-latency bundle) — env-configurable so the
                    # OFF-CLOCK warmer can raise it (FAN_OUT_BUDGET_SECONDS=35) to let
                    # Firecrawl/Scrape.do finish luxury SPAs. LIVE STAYS 12s (the 15s
                    # price clock is sacred); only the warmer's process sets the env.
                    _FAN_OUT_BUDGET = _fan_out_budget_seconds()
                    if _race_deadline is not None:
                        _dl_rem = _race_deadline - time.monotonic()
                        if _dl_rem < _genuine_min_budget_seconds():
                            # Reserve violated DESPITE the upstream clamps (4+
                            # sequential 0.5s floors can still eat ~2-3s in a
                            # pathological run) — best-effort by design; the INFO
                            # makes the violation rate measurable at live-tuning.
                            logger.info(
                                "[PRICE] genuine-priority: fan_out reserve violated "
                                "for %s (%.2fs left < %.1fs reserve)",
                                full_name, _dl_rem, _genuine_min_budget_seconds(),
                            )
                        # Deadline-aware budget: never run the waves past the outer
                        # cancel pointlessly. Deliberately NOT floored at the
                        # reserve — if upstream ate through the clamp floors,
                        # extending past the deadline is useless (the outer
                        # wait_for cancels anyway). Flag-OFF this whole block is
                        # skipped: _FAN_OUT_BUDGET stays the bare
                        # _fan_out_budget_seconds() value (byte-identical).
                        _FAN_OUT_BUDGET = min(
                            _FAN_OUT_BUDGET, max(0.5, _dl_rem))
                    _ps_mark("pre_fan_out")  # WS2 — discovery+ranking done, entering scrape waves
                    _t15_start = time.monotonic()
                    for _wave in ("curl", "render"):
                        _remaining = _FAN_OUT_BUDGET - (time.monotonic() - _t15_start)
                        if _remaining <= 0.5:
                            break  # shared 12s budget spent — fall through to Tier 2
                        _scrapers = _build_escalation_scrapers(
                            candidate_urls=candidate_urls,
                            full_name=full_name,
                            currency=currency,
                            scraping_mode=scraping_mode,
                            wave=_wave,
                        )
                        if not _scrapers:
                            continue  # render wave empty when no URL needs render
                        _wave_t0 = time.monotonic()  # R-W18 (W1-8b) — per-wave summary
                        _wave_finished = [0]  # R-W18 fixer — scrapers that returned/raised
                        # US IN-STOCK-FIRST: {} unless its switch is on, so the call is today's.
                        _hold_kw = self._in_stock_hold_kwargs(
                            full_name, category, _in_stock_limit, _wave_t0, _remaining)
                        try:
                            _fan = await asyncio.wait_for(
                                fan_out_price_lookup(
                                    product={"full_name": full_name, "brand": brand},
                                    scrapers=[_count_finished(_s, _wave_finished) for _s in _scrapers],
                                    scraping_mode=scraping_mode,
                                    **_hold_kw,
                                ),
                                timeout=_remaining,
                            )
                        except asyncio.TimeoutError:
                            # US IN-STOCK-FIRST: a held page outlives the budget's timeout.
                            _fan = (_hold_kw.get("hold") or {}).get("box", {}).get("fan")
                            if _fan is not None:
                                _fan["cancelled_count"] = max(0, len(_scrapers) - _wave_finished[0])
                            if _fan is None:
                                # R-W18 (W1-8b) — fan_out's own counts are lost on
                                # this branch (it was cancelled); pending = the wave's
                                # scrapers that had NOT returned or raised when the
                                # budget fired (counted by _count_finished).
                                logger.info(
                                    "[FANOUT] wave=%s TIMEOUT pending=%d elapsed=%.2f",
                                    _wave, len(_scrapers) - _wave_finished[0],
                                    time.monotonic() - _wave_t0,
                                )
                                logger.info(
                                    "[PRICE] Tier 1.5 %s-wave hit the shared 12s budget for "
                                    "%s; %s", _wave, full_name,
                                    "trying render wave" if _wave == "curl" else "falling through to Tier 2",
                                )
                                continue
                        except Exception as e:  # noqa: BLE001
                            logger.warning(f"[PRICE] Tier 1.5 {_wave}-wave failed: {e}")
                            continue
                        _ps_mark(f"fan_out_{_wave}")  # WS2 — per-wave scrape wall
                        # R-W18 (W1-8b) — ONE grep-stable summary per wave. completed =
                        # scrapers that returned (None or a value) before the wave
                        # ended. NOTE: production scrapers swallow their fetch errors
                        # and return None, so failed stays 0 for them; the per-scraper
                        # `[ADAPTER DROP] fanout:` lines (FETCH-FAIL for a fetch that
                        # got no page, ERROR for an escaped bug) are the failure signal.
                        try:
                            _fan_failed = int(_fan.get("failed_count") or 0)
                            _fan_cancelled = int(_fan.get("cancelled_count") or 0)
                            logger.info(
                                "[FANOUT] wave=%s completed=%d failed=%d cancelled=%d elapsed=%.2f",
                                _wave, max(0, len(_scrapers) - _fan_failed - _fan_cancelled),
                                _fan_failed, _fan_cancelled, time.monotonic() - _wave_t0,
                            )
                        except Exception:  # noqa: BLE001 — a log line must never fork the cascade
                            pass
                        # Fragrance same-size re-selection — RETAIN this wave's
                        # completed candidates (best + alternates) so a later
                        # pair-level reconcile can re-rank them to the COMMON target
                        # size without a new fetch. Accumulates across the curl +
                        # render waves; pure stash, no behaviour change to selection.
                        try:
                            _retained = []
                            _fan_best = _fan.get("best")
                            if _fan_best:
                                _retained.append(_fan_best)
                            _retained.extend(_fan.get("alternates") or [])
                            if _retained:
                                self._price_candidates.setdefault(full_name, []).extend(_retained)
                        except Exception:  # noqa: BLE001 — retention must never block a price
                            pass
                        _winner = await _finalize_fan_winner(_fan)
                        if _hold_kw:
                            self._held_pages.pop(full_name, None)  # the winner step is done: its box is spent
                        if _fan.get("hold"):  # one line per held page: names and numbers only
                            try:
                                logger.info(
                                    "[PRICE] held page: wave=%s finished=%d waited=%.2f outcome=%s", _wave,
                                    _wave_finished[0], time.monotonic() - _fan["hold"]["began"],
                                    _fan["hold"]["outcome"],
                                )
                            except Exception:  # noqa: BLE001 - a log line must never fork the cascade
                                pass
                        if _winner is not None:
                            # Curl-wave win → genuine BH price, no render credits burned.
                            return _winner

                # S3 — the ranked discovery/fan_out yielded nothing. A parked
                # reseller Shopify hit (real BH price) is a better answer than a GPT
                # estimate, so use it as the fallback now (it did NOT pre-empt the
                # official-brand ranking — that already ran above and came up empty).
                if shopify_fallback:
                    win_domain = str(
                        shopify_fallback.get("retailer") or ""
                    ).replace("www.", "").lower()
                    shopify_fallback["source_method"] = shopify_fallback.get(
                        "source_method", "shopify_json"
                    )
                    self._tier15_routes[full_name] = {
                        "route": "shopify_fallback",
                        "source_weight": score_source(
                            shopify_fallback.get("url", "") or f"https://{win_domain}",
                            category,
                        ),
                    }
                    record_tier15_attempt(category)
                    record_tier15_hit(category, win_domain or None)
                    await self._persist_genuine_price(
                        cache_key, shopify_fallback, brand, name, variant, region, full_name, category)
                    shopify_fallback["_cached"] = False
                    logger.info(
                        "[PRICE] Shopify reseller FALLBACK used for %s: %.3f %s via %s "
                        "(fan_out empty; real BH price beats estimate)",
                        full_name, shopify_fallback["amount"], currency, win_domain,
                    )
                    return shopify_fallback

            # S3 #34 — reached here without consuming the speculative discovery
            # prefetch (escalation didn't fire, or fired-then-fell-through). Cancel
            # any still-pending prefetch tasks so they don't orphan into Tier 2/3.
            _cancel_prefetched_discovery()

            # INC-SLOW1 (B1): the early local site search let the page reading run
            # and miss sooner than before. The later stages (a paid search, model
            # calls, cache writes, the no-price marker) keep their old start: not
            # before the race limit, so the caller's cut ends a race cut today as before. A
            # caller without a cut runs them after the wait.
            if _slow1_hold:
                _slow1_wait = _slow1_not_before - time.monotonic()
                if _slow1_wait > 0:
                    logger.info("[PRICE] early site discovery hold")
                    await asyncio.sleep(_slow1_wait)

            # --- Tier 2: GPT extraction from search context ---
            if is_supplement:
                iherb_query = re.sub(
                    r'\b\d+\s*(softgels?|capsules?|tablets?|gummies?|caplets?|count|ct)\b',
                    '', search_query, flags=re.IGNORECASE
                ).strip()
                iherb_query = re.sub(
                    r'\b(supplement|vitamin|vitamins|mineral|minerals)\b',
                    '', iherb_query, flags=re.IGNORECASE
                ).strip()
                iherb_query = re.sub(r'\s+', ' ', iherb_query)
                typed_text.note_shortened(search_query, iherb_query)  # LOG-RED-2
                iherb_cc = region_info["code"]

                # WS-2 (genuine-bh bundle) — reject-reason tracing, flag-gated
                # no-op in prod (reuses the DEBUG_STAGE_TIMINGS pattern). One
                # [SUPPL_REJECT] INFO per drop point so a dropped genuine price is
                # diagnosable without burning a real eval run.
                _suppl_debug = _debug_timings_enabled()

                def _suppl_reject(stage: str, reason: str) -> None:
                    if _suppl_debug:
                        logger.info(
                            "[SUPPL_REJECT] stage=%s reason=%s name=%s",
                            stage, reason, full_name[:60],
                        )

                def _maybe_park_supplement(price_obj: Dict[str, Any]) -> None:
                    """G3 trustworthy park — stash a supplement-stage price on self so
                an outer wait_for cancel still yields it via _price_fallback_on_miss.
                GATED by is_price_showable so a retailer-less gpt_organic_extract /
                sample / accessory leak is NEVER parked."""
                    try:
                        if is_price_showable(full_name, price_obj):
                            self._parked_price[full_name] = dict(price_obj)
                        else:
                            _suppl_reject("park", "not_showable")
                    except Exception:
                        pass

                # --- Stage 1: iHerb direct (bounded ~4s) ---
                # The inner curl runs in run_in_executor (can't hard-cancel); the
                # inner curl timeout was shrunk to ~4s in price_service so the
                # executor thread can't leak past this outer wait_for.
                iherb_price = None
                try:
                    iherb_price = await asyncio.wait_for(
                        fetch_iherb_price(iherb_query, brand, full_name, iherb_cc, currency),
                        timeout=4.0,
                    )
                except asyncio.TimeoutError:
                    _suppl_reject("iherb", "wait_for_timeout")
                    iherb_price = None
                if iherb_price:
                    iherb_price["_cached"] = False
                    if iherb_price.get("iherb_rating"):
                        self._shopping_items_cache[full_name] = [{
                            "source": "iHerb",
                            "rating": iherb_price["iherb_rating"],
                            "ratingCount": iherb_price.get("iherb_review_count"),
                            "link": iherb_price["url"],
                            "title": full_name,
                        }]
                    _maybe_park_supplement(iherb_price)
                    # B6 — only cache under the request key when the resolved iHerb
                    # product's identity matches the request (defense-in-depth).
                    if should_cache_price(full_name, iherb_price, category):
                        # Issue #53 — bypass site 3 of 5 (iHerb direct).
                        await self._cache_price_and_clear_sentinel(cache_key, iherb_price)
                    return iherb_price

                iherb_task = search_web(f"{iherb_query} iherb price", num_results=5, country=iherb_cc)
                bh_pharmacy_task = search_web(f"{brand} {name} price", num_results=5, country="bh")
                iherb_results, bh_pharmacy_results = await asyncio.gather(iherb_task, bh_pharmacy_task)
                self._track_serper_cost()
                self._track_serper_cost()
                iherb_organic = iherb_results.get("organic", [])
                bh_organic = bh_pharmacy_results.get("organic", [])

                # --- Stage 2: BH pharmacy JSON-LD (bounded ~5s) ---
                # Guards the 2×3×10≈60s worst case of the inner _try_pharmacy_urls
                # loop at price_service.py.
                pharmacy_price = None
                try:
                    pharmacy_price = await asyncio.wait_for(
                        fetch_pharmacy_price(
                            bh_organic, brand, full_name, currency,
                            track_serper_cost_fn=self._track_serper_cost,
                        ),
                        timeout=5.0,
                    )
                except asyncio.TimeoutError:
                    _suppl_reject("pharmacy", "wait_for_timeout")
                    pharmacy_price = None
                if pharmacy_price:
                    pharmacy_price["_cached"] = False
                    _maybe_park_supplement(pharmacy_price)
                    # B6 — cache under the request key only on a resolved-identity match.
                    if should_cache_price(full_name, pharmacy_price, category):
                        # Issue #53 — bypass site 4 of 5 (BH pharmacy JSON-LD).
                        await self._cache_price_and_clear_sentinel(cache_key, pharmacy_price)
                    return pharmacy_price

                # --- Stage 3: page-scrape known supplement/pharmacy PDPs (bounded ~3s) ---
                known_supplement_retailers = {"iherb.com", "bn.boots.com", "bolo.bh", "amazon.com", "noon.com"}
                # Genuine-BH orphan-row fix (2026-06-27) — the supplement branch never
                # runs the Serper `site:` discovery cascade, so the bahrain-tier curl/
                # JSON-LD catalog supplement sources (sporter.com / drnutrition.com /
                # matgarbahrain.com / healbahrain.com / ymhonlinepharmacy.com.bh /
                # lilyorganicsbh.com / mumzworld.com — all status=live, currency=BHD,
                # genuine page_scrape_jsonld, curl-200 verified live: sporter 56.39 /
                # drnutrition 12.44 BHD) had NO consumer here. Admit them so (a) Stage-3
                # page-scrape curls their PDP when bh_organic surfaces it (genuine BHD),
                # and (b) the CDE-2 deterministic retailer attribution
                # (_match_bh_organic_retailer) labels a Tier-2 GPT-organic price as a real
                # local_bhd retailer instead of pending. Registry-derived (no hardcoded
                # drift) + gated by ENABLE_BH_GCC_CATALOG_SOURCES (the selector returns []
                # with the flag OFF → byte-identical to today). $0: no new Serper, no
                # render — only curls/attributes links Serper already returned. No-fab
                # preserved: attribution still requires a deterministic brand+name token
                # match, and Stage-3 only scrapes a real curled price.
                try:
                    for _cs in get_curl_pagescrape_sources_for_category("supplements"):
                        _csd = (_cs.domain or "").replace("www.", "").strip().lower()
                        if _csd:
                            known_supplement_retailers.add(_csd)
                except Exception:  # noqa: BLE001 — registry read must never break pricing
                    pass
                if ENABLE_PAGE_SCRAPE:
                    async def _page_scrape_supplement_stage():
                        for item in (iherb_organic + bh_organic)[:5]:
                            link = item.get("link", "")
                            link_domain = urlparse(link).netloc.replace("www.", "")
                            if link_domain in known_supplement_retailers or link_domain in PHARMACY_DOMAINS:
                                pp = await fetch_page_price(link, full_name, currency)
                                if pp and pp.get("amount"):
                                    return pp
                        return None

                    page_price = None
                    try:
                        page_price = await asyncio.wait_for(
                            _page_scrape_supplement_stage(), timeout=3.0,
                        )
                    except asyncio.TimeoutError:
                        _suppl_reject("page_scrape", "wait_for_timeout")
                        page_price = None
                    if page_price and page_price.get("amount"):
                        page_price["_cached"] = False
                        _maybe_park_supplement(page_price)
                        # Gate the supplement page_scrape write on the fail-closed identity check
                        # (coverage review D — was the one genuine write that bypassed
                        # should_cache_price, able to cache an OOS / no-url / wrong-variant price).
                        # Still RETURN it for display so the chokepoint pends an OOS/unverifiable one.
                        if should_cache_price(full_name, page_price, category):
                            # Issue #53 — bypass site 5 of 5 (supplement page-scrape).
                            await self._cache_price_and_clear_sentinel(cache_key, page_price)
                        return page_price

                combined_organic = iherb_organic + bh_organic
                if combined_organic:
                    organic_results = {"organic": combined_organic, "knowledge_graph": None}
                else:
                    organic_results = {"organic": [], "knowledge_graph": None}
            else:
                organic_results = await search_price_organic(search_query, region_info["code"])
                self._track_serper_cost()

            search_results["organic"] = organic_results.get("organic", [])
            search_results["knowledge_graph"] = organic_results.get("knowledge_graph")
            search_context = self._format_search_results(search_results)
            price, usage = await extract_price(brand, name, variant, region, search_context)
            self._track_gpt_cost(usage)
            sanitize_gpt_price(price)
            _convert_gpt_price_currency(price, currency)
            # INC-M1c-R (ORCH-M1CR-C): after a refusal by the twin guard the row that checks this tier's answer
            # can be missing, and this tier read that row: without a title, or with a refused one, no price.
            if _m1cr_refusals and price and price.get("title") in (None, "", *_m1cr_refusals):
                price = None
            if price and price.get("amount"):
                # WS-2 CDE-2 (genuine-bh bundle) — DETERMINISTIC retailer attribution.
                # When the Tier-2 GPT extract has an amount but NO retailer AND the
                # iHerb organic results are empty (so the iHerb-fallback below won't
                # fire), try to attribute a retailer ONLY from a bh_organic item that
                # DETERMINISTICALLY ties to this product: the item's link domain must
                # be a known BH pharmacy / supplement retailer AND its title/snippet
                # must token-match the product (brand + name). NO match → leave the
                # honest gpt_organic_extract (it pends). NEVER guess a retailer.
                if (
                    is_supplement
                    and price.get("amount")
                    and not price.get("retailer")
                    and not iherb_organic
                ):
                    _matched = self._match_bh_organic_retailer(
                        bh_organic, brand, name, full_name,
                        known_supplement_retailers,
                    )
                    if _matched:
                        price["retailer"] = _matched["retailer"]
                        price["url"] = _matched["url"]
                        price["source_method"] = "local_bhd"
                        if _suppl_debug:
                            logger.info(
                                "[SUPPL_REJECT] stage=cde2 reason=attributed name=%s "
                                "retailer=%s", full_name[:60], _matched["retailer"],
                            )
                    else:
                        _suppl_reject("cde2", "no_deterministic_match")
                # PHANTOM-PRICE FIX (team-lead gate-review 2026-06-14): a Tier-2
                # GPT-organic extract WITHOUT a retailer is a GUESS from search
                # snippets, NOT a cited genuine-BH retailer price — it must NOT be
                # stamped local_bhd (a fabricated genuine-BH label violates Ahmed's
                # no-fabrication directive; retailer=None + local_bhd was the red
                # flag). Only a GPT extract that names a real retailer (e.g. "noon BHD
                # 244" lifted from a snippet) is a cited price → local_bhd/converted.
                # Supplements get the iHerb retailer assigned below, so they qualify.
                _has_retailer = bool(price.get("retailer")) or (is_supplement and iherb_organic)
                # M13-44 — original_currency may be an explicit JSON null; coerce so
                # `.upper()` cannot crash the Tier-2 label branch (a null degrades to
                # local_bhd/gpt_organic_extract here, never a raise out of the tier).
                original_cur = str(price.get("original_currency") or "").upper()
                if not _has_retailer:
                    # Retailer-less GPT guess — honest gpt_* label, never genuine-BH.
                    price["source_method"] = "gpt_organic_extract"
                elif original_cur and original_cur != currency:
                    price["source_method"] = "converted_usd"
                else:
                    price["source_method"] = "local_bhd"
                if is_supplement:
                    if iherb_organic and not price.get("retailer"):
                        price["retailer"] = "iHerb"
                        price["url"] = f"https://{iherb_cc}.iherb.com/search?kw={quote_plus(full_name)}"
                else:
                    # S3-reopen T1 (team-lead Decision-F 2026-06-14) — ABSOLUTE
                    # plausibility, NOT deviation-from-GPT. The Tier-2 price is a real
                    # cited (organic-extracted) number; the GPT training estimate is
                    # a guess and the judge of NOTHING. The OLD code computed a
                    # GPT-relative band and annotated price_deviates_from_estimate
                    # (and pre-that, SWAPPED in the estimate — the "real price thrown
                    # away for a guess" violation). Now: a plausible real price is
                    # KEPT with its honest converted_usd/local_bhd label, EVEN IF it
                    # differs 2-3x from the guess (the guess being wrong is exactly
                    # why we don't trust it). A grossly-IMPLAUSIBLE amount is a
                    # wrong-scrape (installment / accessory / currency error) — it is
                    # DROPPED (not promoted) so the cascade falls to the tier-8
                    # estimate, the lesser evil. No GPT estimate is fetched to veto.
                    # Accuracy guard (Ahmed: "no wrong scrapes", ALL categories) — a
                    # cited price extracted from search snippets can be the WRONG SKU (a
                    # 537 BHD S24-Ultra listing matched to an "S24" query). When a parked
                    # converted_usd reference exists (a url-backed gl=us real price), a
                    # cited number deviating wildly from it (>2.5x or <0.4x) is almost
                    # certainly the wrong product — drop it so the verifiable converted
                    # tier wins. Plain category plausibility bounds are too loose to
                    # separate an S24 (~126) from an S24 Ultra (~537); the converted
                    # reference is the per-product anchor. NO reference -> KEEP the cited
                    # price (best real signal we have; preserves organic-beats-estimate).
                    # Category-general: fires wherever a converted reference exists.
                    _bhd_amt = _convert_to_bhd(price["amount"], currency)
                    _ref_bhd = None
                    if converted_fallback and converted_fallback.get("amount"):
                        _ref_bhd = _convert_to_bhd(
                            converted_fallback["amount"],
                            converted_fallback.get("currency", currency),
                        )
                    _wrong_sku = bool(
                        _ref_bhd and _ref_bhd > 0
                        and not (0.4 <= _bhd_amt / _ref_bhd <= 2.5)
                    )
                    # CDE-4 — track whether an ACCURACY guard (not a plain wrong-SKU /
                    # implausibility-band reject) dropped this real organic-extract
                    # price. Only the two named guards mark the estimate as a transient
                    # guard reject (cap negcache to 24h); a structural plausibility miss
                    # stays a 30d dead-end.
                    _t2_hv_reject = is_implausible_high_value_price(full_name, _bhd_amt)
                    _t2_lowfrag_reject = is_implausible_low_fragrance_price(
                        full_name, _bhd_amt, price.get("title")
                    )
                    if (
                        _wrong_sku
                        or not is_price_plausible(_bhd_amt, category)
                        or _t2_hv_reject
                        # #17 B1 — reject a designer-fragrance organic-extract price
                        # implausibly low for its detected/expected size (sample/decant).
                        or _t2_lowfrag_reject
                    ):
                        price = None
                        if _t2_hv_reject or _t2_lowfrag_reject:
                            _guard_rejected_this_request = True  # CDE-4
                if price and price.get("amount"):
                    if price.get("retailer") and not price.get("url"):
                        price["url"] = build_retailer_url(price["retailer"], full_name)
                    # WS-2 G3 trustworthy park — only a showable (genuine, real-retailer,
                    # non-sample) Tier-2 price is stashed; a retailer-less
                    # gpt_organic_extract fails is_price_showable and is NEVER parked.
                    if is_supplement:
                        _maybe_park_supplement(price)
                    await self._persist_genuine_price(
                        cache_key, price, brand, name, variant, region, full_name, category)
                    price["_cached"] = False
                    return price

            # --- Broader search fallback ---
            broader_name = full_name
            for _ in range(3):
                stripped = MODEL_VARIANT_PATTERN.sub('', broader_name).strip()
                if stripped == broader_name:
                    break
                broader_name = stripped

            if broader_name != full_name and not is_supplement:
                typed_text.note_shortened(full_name, broader_name)  # LOG-RED-2
                broader_results = await search_product_prices(broader_name, region_info["code"])
                self._track_serper_cost()
                broader_shopping = broader_results.get("shopping", [])
                if broader_shopping:
                    price = extract_price_from_shopping(
                        broader_name, broader_shopping, currency,
                        shopping_region=broader_results.get("shopping_region"),
                        category=category, bare_refusals=_pc2_bare_refusals,
                    )
                    if price and price.get("amount"):
                        price.pop("retailer_score", None)
                        await self._persist_genuine_price(
                            cache_key, price, brand, name, variant, region, full_name, category)
                        price["_cached"] = False
                        return price

            # --- §5 tier-7: parked CONVERTED_USD fallback (before the GPT estimate) ---
            # Approach A — the genuine-BH curl+render tiers + broader search all
            # missed; the converted_usd Tier-1 price we parked is a REAL cited price
            # (gl=us, labeled indicative), so it BEATS the GPT estimate (tier-8).
            if converted_fallback and converted_fallback.get("amount"):
                # W4-2 — a row whose search url was split off to the private
                # ``_discovery_url`` must not get it re-minted into ``url``
                # (the load-bearing edit, ruling R2). No key -> today's backfill.
                if (converted_fallback.get("retailer")
                        and not converted_fallback.get("url")
                        and not _discovery_url_of(converted_fallback)):
                    converted_fallback["url"] = build_retailer_url(
                        converted_fallback["retailer"], full_name
                    )
                await self._persist_genuine_price(
                    cache_key, converted_fallback, brand, name, variant, region, full_name, category)
                # Task 1.3 — the FULL genuine-BH cascade ran and missed; this is a
                # structural dead-end. Record it so the next call skips the cascade.
                self._record_negative_price_cache(cache_key, converted_fallback)
                converted_fallback["_cached"] = False
                # The parked slot now also carries a genuine local_bhd price on a
                # listing URL (ENABLE_PARK_LISTING_URL_TIER1) — log the ACTUAL
                # source_method so ops reading genuine-share from Railway logs aren't
                # told a native-BHD shelf price is converted_usd.
                logger.info(
                    "[PRICE] parked %s fallback used for %s (BH curl+render "
                    "missed; beats GPT estimate)",
                    converted_fallback.get("source_method") or "converted_usd", full_name,
                )
                return converted_fallback

            # --- Tier 3: GPT training data fallback ---
            if tier3_estimate is None:
                tier3_estimate, usage = await extract_price_from_training_data(brand, name, variant, region)
                self._track_gpt_cost(usage)
                sanitize_gpt_price(tier3_estimate)
                _convert_gpt_price_currency(tier3_estimate, currency)
            price = tier3_estimate
            if price and price.get("amount"):
                price["estimated"] = True
                # Preserve the gpt_* source_method when the upstream extractor
                # provided one (Bundle E PRICE_SOURCE_RANK lookup needs the
                # specific tier name, not the generic "estimated" alias).
                # Legacy "estimated" stays as the fallback for callers that
                # didn't stamp a specific gpt_* method.
                existing_method = price.get("source_method", "")
                if not (isinstance(existing_method, str) and existing_method.startswith("gpt_")):
                    price["source_method"] = "estimated"
                if price.get("retailer") and not price.get("url"):
                    price["url"] = build_retailer_url(price["retailer"], full_name)
                # `category=` is the read-parity thread (cache-coherence finding
                # #3): the guard revalidates the existing L1 entry's identity with
                # the SAME `_cache_price_identity_ok(cached, brand, name, category)`
                # this function's own L1 read applies, and that verdict is
                # category-sensitive. Keyword-only at the call site so the
                # signature default (None) stays the answer for any other caller.
                # Flag OFF -> the guard body is never entered and the argument is
                # never read: byte-identical.
                _tier3_persisted = await self._persist_tier3_estimate(
                    cache_key, brand, name, variant, region, price,
                    category=category)
                # Task 1.3 — Tier-3 GPT estimate means no real BH price exists; the
                # cascade is a structural dead-end. Record it so we don't re-run the
                # full discovery+scrape next time (just serve this estimate from the
                # negative cache).
                # CDE-4 — but if a real candidate was DROPPED by an accuracy guard this
                # request (a wrong-cheap accessory / sample leak), this estimate is a
                # TRANSIENT guard reject, not structural: cap the negcache to 24h so a
                # later-correct PDP isn't suppressed 30d.
                # Codex HIGH-3 — likewise, if a mechanism="sitemap" discovery index for
                # this category is still COLD (cron OFF / not yet built / expired), the
                # estimate is TRANSIENT: a later off-clock index build can resolve a
                # genuine PDP price. Cap to 24h so the cold-index estimate isn't frozen
                # for 30d after the index becomes available.
                #
                # Issue #54 x #53 — but ONLY when the estimate was actually
                # persisted. `_persist_tier3_estimate` returns False exactly when
                # the ENABLE_GENUINE_PRICE_CLOBBER_GUARD guard fired, i.e. L1
                # already holds a GENUINE price for this key. That is the direct
                # DISPROOF of a structural dead-end — a genuine BH price exists
                # right now — so planting a `nogenuine:` sentinel there would be a
                # lie, and a durable one: the sentinel is NEGATIVE_PRICE_CACHE_TTL
                # (30d) while the genuine entry it defers to is
                # GENUINE_PRICE_CACHE_TTL (7d) at L1 and the same window at L2. Once
                # both lapse on day 7 the negcache read (which sits AFTER the L1 and
                # L2 reads) would serve this day-0 estimate for the remaining ~23
                # days, and #53's deleter (`_cache_price_and_clear_sentinel`) can
                # never fire again because the sentinel short-circuits the cascade
                # before any live resolution runs. Withholding the sentinel costs
                # one re-run of the cascade later and keeps the two fixes composable.
                #
                # Flag OFF -> `_persist_tier3_estimate` always returns True, so this
                # is the same unconditional call with the same arguments in the same
                # order: byte-identical.
                # PC2 (ORCH-PC2-D (c)), switch read first: after a bare-number
                # refusal in this request, write NO sentinel (the next request
                # reruns the cascade, as today). Flag OFF: unchanged.
                _pc2_no_sentinel = (
                    shopping_bare_number_refusal_enabled() and bool(_pc2_bare_refusals)
                )
                if not (_pc2_no_sentinel or _m1cr_refusals):
                    if _tier3_persisted:
                        self._record_negative_price_cache(
                            cache_key, price,
                            guard_rejected=_guard_rejected_this_request,
                            transient_discovery=sitemap_discovery_is_cold(category),
                            # R4 — a Serper-outage estimate is TRANSIENT too: the discovery
                            # tiers all errored, so the cascade ran blind; cap to 24h so the
                            # outage never freezes the estimate for 30 days.
                            discovery_degraded=_discovery_degraded,
                            # Codex re-review HIGH-3 — stamp the RAW cold sitemap domains
                            # (NOT cron-gated) so a 30d-negcached estimate written while the
                            # cron was OFF gets read-side-invalidated the moment the index warms.
                            category=category,
                        )
                    else:
                        logger.info(
                            "[PRICE] nogenuine sentinel NOT planted for %s: the clobber "
                            "guard kept a genuine L1 price, so this Tier-3 estimate is "
                            "the OPPOSITE of a structural dead-end (#54 x #53)",
                            cache_key,
                        )
                price["_cached"] = False
                return price

            return {"amount": None, "currency": currency, "_cached": False}
        finally:
            # M13-30: ~18 speculative ensure_future tasks (discovery search_web +
            # direct adapter fetches) are created above and cancelled at each
            # NORMAL return, but an outer wait_for cancel / any raise unwinds past
            # those calls and orphans them. This finally makes every exit path
            # converge on the existing idempotent cleanup (which chains
            # _cancel_prefetched_direct); already-consumed / ownership-transferred
            # tasks were cleared from their lists, so this is a no-op for them.
            _cancel_prefetched_discovery()

    async def _get_reviews(
        self, brand: str, name: str, variant: Optional[str], search_query: str,
        nocache: bool = False, category: str = "other",
        retailer_ratings: Optional[List[Dict]] = None, search_results: Optional[Dict] = None
    ) -> Dict[str, Any]:
        """Get reviews with caching."""
        return await _get_reviews_standalone(
            brand, name, variant, search_query, nocache=nocache,
            category=category, retailer_ratings=retailer_ratings,
            search_results=search_results,
            track_serper_cost_fn=self._track_serper_cost,
            track_gpt_cost_fn=self._track_gpt_cost,
        )

    async def _get_verified_rating(self, full_name: str, cache_view: Optional[Dict] = None) -> Dict[str, Any]:
        """Get verified rating. W4-7 Part C: `cache_view` (flag ON) is the
        {full_name: rows-under-the-_get_price-key} lookup; None = today's cache."""
        return await get_verified_rating(
            full_name, self._shopping_items_cache if cache_view is None else cache_view,
            track_serper_cost_fn=self._track_serper_cost)

    async def _smart_fallback_extract(
        self,
        brand: str,
        name: str,
        variant: Optional[str],
        category: str,
        missing_fields: List[str],
    ) -> Dict[str, Any]:
        """Targeted Serper + small GPT extract for missing critical schema fields.

        Capped at 5s by asyncio.wait_for so the parallel Phase 2 gather can't
        be dragged past its budget. Returns {field: value} for fields filled;
        empty dict on timeout / failure (callers must treat empty as no-op).

        D2 post-deploy tuning: bumped 3s -> 5s after Intervention 1 moved
        reviews to Phase 1, freeing Phase 2 wall budget. Cold-cache Serper +
        OpenAI sometimes exceeded 3s, dropping the fallback fill silently.
        """
        if not missing_fields:
            return {}

        # UNIT D1 — same contract as Tier 2: `extract_specs_targeted` returns
        # no `<field>_source`, so a fill here would put an uncited value into a
        # dict whose whole invariant is that every field is cited.
        # See _no_fabrication_blocks_refill().
        if _no_fabrication_blocks_refill("smart_fallback"):
            return {}

        try:
            fields_text = " ".join(missing_fields).replace("_", " ")
            full_name = f"{brand} {name} {variant or ''}".strip()
            query = f"{full_name} {fields_text} specifications"

            async def _do_extract() -> Dict[str, Any]:
                from app.services import openai_service as _openai_svc

                search_results = await search_web(query, num_results=5)
                self._track_serper_cost()

                snippets = []
                for hit in (search_results.get("organic") or [])[:5]:
                    snippet = hit.get("snippet", "")
                    if snippet:
                        snippets.append(snippet)
                context = "\n".join(snippets[:5])

                if not context:
                    return {}

                return await _openai_svc.extract_specs_targeted(
                    brand=brand,
                    name=name,
                    variant=variant,
                    category=category,
                    fields=missing_fields,
                    context=context,
                )

            return await asyncio.wait_for(_do_extract(), timeout=5.0)
        except asyncio.TimeoutError:
            logger.info(
                f"[SMART_FALLBACK] Timeout for {brand} {name} fields {missing_fields}"
            )
            return {}
        except Exception as e:
            logger.warning(f"[SMART_FALLBACK] Error for {brand} {name}: {e}")
            return {}

    # ============================================
    # Formatting helpers (kept in orchestrator)
    # ============================================

    def _format_search_results(self, results: Dict) -> str:
        """Format search results into context string.

        M18 PO-prompts-05: titles/snippets are third-party, SEO-controllable
        text headed into a GPT prompt — each field is run through
        ``sanitize_untrusted_block`` so a literal region tag in a page title
        cannot escape the untrusted region the digest is wrapped in
        (defense in depth with the ``_wrap_search_context`` chokepoint in
        extraction_service; the neutralization is idempotent).
        """
        from app.utils.prompt_sanitizer import sanitize_untrusted_block

        if not results:
            return "No search results available."
        formatted = []
        organic = results.get("organic", [])[:5]
        for i, r in enumerate(organic):
            title = sanitize_untrusted_block(r.get("title", ""))
            snippet = sanitize_untrusted_block(r.get("snippet", ""))
            formatted.append(f"{i+1}. {title}\n   {snippet}")
        shopping = results.get("shopping", [])[:3]
        if shopping:
            formatted.append("\n--- Shopping Results ---")
            for s in shopping:
                title = sanitize_untrusted_block(s.get("title", ""))
                price = sanitize_untrusted_block(s.get("price", ""))
                source = sanitize_untrusted_block(s.get("source", ""))
                formatted.append(f"- {title}: {price} ({source})")
        return "\n".join(formatted)

    def _format_numbered_search_results(self, results: Dict) -> Tuple[str, List[str]]:
        """Format search results with [snippet_N] labels.

        M18 PO-prompts-05: same per-field ``sanitize_untrusted_block`` pass as
        ``_format_search_results`` above. ``raw_snippets`` are built from the
        SANITIZED text on purpose — they feed the fact-check comparison
        against the model's citations, and must match what the model saw.
        """
        from app.utils.prompt_sanitizer import sanitize_untrusted_block

        if not results:
            return "No search results available.", []
        formatted = []
        raw_snippets = []
        organic = results.get("organic", [])[:5]
        for i, r in enumerate(organic):
            title = sanitize_untrusted_block(r.get("title", ""))
            snippet = sanitize_untrusted_block(r.get("snippet", ""))
            snippet_text = f"{title} - {snippet}"
            raw_snippets.append(snippet_text)
            formatted.append(f"[snippet_{i+1}] {title}\n   {snippet}")
        shopping = results.get("shopping", [])[:3]
        if shopping:
            formatted.append("\n--- Shopping Results ---")
            for s in shopping:
                title = sanitize_untrusted_block(s.get("title", ""))
                price = sanitize_untrusted_block(s.get("price", ""))
                source = sanitize_untrusted_block(s.get("source", ""))
                formatted.append(f"- {title}: {price} ({source})")
        return "\n".join(formatted), raw_snippets

    def _calculate_freshness(self, product: Dict) -> str:
        """Calculate overall data freshness."""
        specs_cached = (product.get("specs") or {}).get("_cached", True)
        price_cached = (product.get("price") or {}).get("_cached", True)
        reviews_cached = (product.get("reviews") or {}).get("_cached", True)
        if not specs_cached and not price_cached:
            return "live"
        elif specs_cached and price_cached and reviews_cached:
            return "cached"
        else:
            return "mixed"

    # ============================================
    # Cost tracking
    # ============================================

    async def _persist_genuine_price(self, cache_key, price_obj, brand, name, variant,
                                     region, full_name, category):
        """B6 — cache (Redis) + persist (L2 DB) a resolved genuine price under the
        request key ONLY when its identity matches the request (should_cache_price).
        A no-op for an already-select_best-selected price (same matcher), so it never
        blocks a legit price; it blocks a wrong-identity price that bypassed the
        selector from being cached under the requested product for the genuine TTL.

        #115 — now async: the Redis SET goes through _cache_set_async
        (ENABLE_ASYNC_REDIS_OFFLOAD; inline byte-identical when OFF) instead of
        blocking the loop. Every call site awaits it; the L2 DB half stays
        fire-and-forget (and its .execute() is run_db-wrapped in
        product_data_service.save_price)."""
        if not should_cache_price(full_name, price_obj, category):
            # INC-P2 P2R-4 (UNFLAGGED, log-only): why the write was refused.
            _p2_cache_skip_line(full_name, price_obj, category, "persist")
            return
        await self._cache_price_and_clear_sentinel(cache_key, price_obj)
        self._save_price_to_db(cache_key, brand, name, variant, region, price_obj)

    # ------------------------------------------------------------------ INC-P2
    # PRICE-NOT-LOST (ENABLE_PRICE_NOT_LOST, default OFF, read per call).
    _P2_CACHE_WRITE_TIMEOUT_S = 1.0  # P2R-5: the inline P2-7 write is bounded

    def _p2_bind_request(self, price_size_cap: bool) -> None:
        """Bind the request's price_size capability (only when the flag is ON) and a
        fresh UNFLAGGED log-only price trace in the current context."""
        try:
            _ps_mod.price_size_cap_bind(bool(price_size_cap) and _ps_mod.price_not_lost_enabled())
            _ps_mod.price_trace_bind()
        except Exception:  # noqa: BLE001 - a binding never fails a compare
            pass

    def _p2_sse_price(self, payload: Dict[str, Any], pd: Dict[str, Any], price: Any, best: Any,
                      retailer: Any, category_used: Any, region: str) -> None:
        """The SSE `prices` entry under the flag: price_service.p2_wire_price over
        the price this block already checked (a non-showable live price stays the
        block's own pending dict), so the event shows what the complete wire shows.
        A fault leaves the flag-OFF entry in place."""
        try:
            from app.services.exchange_rate_service import get_region_currency
            checked = dict(pd, price=price, best_price=best, retailer=retailer)
            view, best_out, retailer_out, _state = _ps_mod.p2_wire_price(
                checked, category_used, get_region_currency(region).upper(),
                _ps_mod.region_currency_guard_enabled(), _ps_mod.price_size_cap())
            payload["price"], payload["best_price"], payload["retailer"] = view, best_out, retailer_out
        except Exception as _p2e:  # noqa: BLE001
            logger.warning("INC-P2 p2 sse wire skipped: %s", type(_p2e).__name__)

    def _p2_park_reseller(self, full_name: str, shop_best: Dict[str, Any], shop_results: Any,
                          currency: str) -> None:
        """P2-9 / P2R-9: park a GENUINE Shopify reseller hit on the request (when
        nothing is parked, or the park is converted / an estimate / a listing url)
        and seed its rows as candidates, as the official branch does. INC-P2F: when
        `shop_best` fails the two tests below (a genuine source method, a missing
        one counting as shopify_json; not an auction marketplace seller), the
        cheapest row of `shop_results` that is a dict with a positive amount and
        passes both is parked instead (the same replace rule) and NOTHING is
        seeded, as main seeds nothing then (seeded rows would move a pair's target
        size, and with ENABLE_GENUINE_PRICE_PRIORITY on a race miss chooses among
        them before the park); no such row: nothing is parked or seeded. When
        `shop_best` passes, parking and seeding are main's. The caller's
        `shopify_fallback` stays `shop_best` (the cheapest row of all)."""
        if not _ps_mod.price_not_lost_enabled():
            return
        try:
            def _passes(r: Dict[str, Any]) -> bool:
                return ((r.get("source_method") or "shopify_json") in _GENUINE_BH_SOURCE_METHODS
                        and not _ps_mod.is_auction_marketplace_seller(r.get("retailer"), r.get("url")))
            cheapest_passes = _passes(shop_best)
            if not cheapest_passes:
                rows = [r for r in (shop_results or []) if isinstance(r, dict) and r.get("amount")
                        and r["amount"] > 0 and _passes(r)]
                if not rows:
                    return
                shop_best = min(rows, key=lambda r: r["amount"])
            method = shop_best.get("source_method") or "shopify_json"
            parked = self._parked_price.get(full_name) or {}
            parked_method = str(parked.get("source_method") or "")
            if (not parked or "converted" in parked_method or "estimate" in parked_method
                    or parked.get("estimated") is True or _ps_mod._is_listing_url(parked.get("url") or "")):
                self._parked_price[full_name] = dict(shop_best, source_method=method)
            if cheapest_passes:  # INC-P2F: the new case seeds nothing, as main seeds nothing then
                self._seed_shortcircuit_candidates(
                    full_name, kind="price_dicts", currency=currency, price_dicts=shop_results,
                )
        except Exception as _p2e:  # noqa: BLE001
            logger.warning("INC-P2 reseller park skipped: %s", type(_p2e).__name__)

    def _pc1_genuine_park(self, full_name: str) -> bool:
        """PC1 PARK-KEEP-GENUINE: True iff the request already holds a GENUINE park for
        `full_name`: a dict with a positive amount whose source_method is in
        _GENUINE_BH_SOURCE_METHODS and holds neither 'converted' nor 'estimate', not
        estimated, not a listing url (the complement of the replaceable test of
        _p2_park_reseller). The converted park of the adapter consume then keeps it.
        Switch OFF: False before any state is read; any fault: False (main's park
        write)."""
        if not _ps_mod.price_not_lost_enabled():
            return False
        try:
            parked = self._parked_price.get(full_name)
            if not isinstance(parked, dict):
                return False
            amount = parked.get("amount")
            if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not amount > 0:
                return False
            method = str(parked.get("source_method") or "")
            if method not in _GENUINE_BH_SOURCE_METHODS or "converted" in method or "estimate" in method:
                return False
            if parked.get("estimated") is True:
                return False
            return not _ps_mod._is_listing_url(parked.get("url") or "")
        except Exception:  # noqa: BLE001 - a fault keeps main's park write
            return False

    async def _p2_cache_reselected(self, products: Any, product_data: Any, region: str) -> None:
        """P2-7 / P2R-5: write a side's re-selected SHOWN price under the key the next
        identical request reads (the Step-1 values `_fetch_product_data` passes to
        `_get_price`), through `_persist_genuine_price` (should_cache_price, the
        source-keyed TTL, the L2 save). Never a pending / estimate / KB /
        marketplace / under-the-floor price; a converted price never overwrites a
        genuine entry. Inline, bounded, and every failure is ONE WARNING."""
        if not _ps_mod.price_not_lost_enabled():
            return
        for i, pd in enumerate((product_data or [])[:2]):
            if not isinstance(pd, dict) or pd.get(_ps_mod.P2_RESELECTED_KEY) is not True:
                continue
            try:
                shown = pd.get(_ps_mod.P2_SHOWN_KEY) or pd.get("price")
                if not isinstance(shown, dict) or shown.get("unavailable") is True:
                    continue
                amount = shown.get("amount")
                if not (isinstance(amount, (int, float)) and amount > 0):
                    continue
                if (_ps_mod._is_estimate_price(shown) or shown.get("_cache_source") == "kb"
                        or _ps_mod.is_auction_marketplace_seller(shown.get("retailer"), shown.get("url"))
                        or not _ps_mod.p2_passes_floor(shown, _ps_mod.typed_size_ml(pd))):
                    continue
                info = products[i] if isinstance(products, list) and i < len(products) else {}
                brand = info.get("brand", "")
                name = info.get("name", "")
                variant = info.get("variant")
                category = canonicalize_category(info.get("category"))
                search_query = info.get("search_query", f"{brand} {name} {variant or ''}")
                key = build_size_aware_price_cache_key(
                    brand, name, variant, region, search_query, category=category)
                full_name = _shopping_cache_key(brand, name, variant)
                # F3 (narrows P2R-5): only (a) the side's OWN typed size, when the key
                # text carries that size, or (b) an untyped side at exactly 100 ml (the
                # basis a bare-name key already means). A partner-dictated size is never
                # written under a key that does not carry it.
                typed = _ps_mod.typed_size_ml(pd)
                listing = _ps_mod.listing_size_ml(shown)
                if typed is not None:
                    key_size = _ps_mod.extract_size_ml_any(f"{brand} {name} {variant or ''}")
                    basis_ok = listing == typed and key_size == typed
                else:
                    basis_ok = listing == _ps_mod._FRAGRANCE_FLAGSHIP_SIZE_ML
                if not basis_ok:
                    _ps_mod.price_trace_note("cache_write", (full_name, "skip_size_basis"))
                    try:
                        logger.info("PRICE_CACHE_SKIP reason=size_basis site=reselect product=%s", full_name)
                    except Exception:  # noqa: BLE001 - a log line never fails the write path
                        pass
                    continue
                clean = {k: v for k, v in shown.items()
                         if not str(k).startswith("_") or k == _ps_mod.P2_SEEN_AT_KEY}
            except Exception as _p2e:  # noqa: BLE001
                logger.warning("INC-P2 cache write skipped: %s", type(_p2e).__name__)
                continue
            if "converted" in str(clean.get("source_method") or ""):
                try:
                    existing = await asyncio.wait_for(_cache_get_async(key), self._P2_CACHE_WRITE_TIMEOUT_S)
                except Exception:  # noqa: BLE001 - an unreadable key is treated as empty
                    existing = None
                if isinstance(existing, dict) and is_genuine_price(existing):
                    _ps_mod.price_trace_note("cache_write", (full_name, "skip_genuine_present"))
                    try:
                        logger.info("PRICE_CACHE_SKIP reason=genuine_present site=reselect product=%s",
                                    full_name)
                    except Exception:  # noqa: BLE001 - a log line never fails the write path
                        pass
                    continue
            # "pending" is replaced by the persist's own skip note on a refusal.
            _ps_mod.price_trace_note("cache_write", (full_name, "pending"))
            try:
                await asyncio.wait_for(
                    self._persist_genuine_price(key, clean, brand, name, variant, region, full_name, category),
                    self._P2_CACHE_WRITE_TIMEOUT_S)
                if ((_ps_mod.price_trace_get() or {}).get("cache_write") or {}).get(full_name) == "pending":
                    _ps_mod.price_trace_note("cache_write", (full_name, "reselected"))
            except Exception as _p2e:  # noqa: BLE001 - the response never waits on or fails for it
                _ps_mod.price_trace_note("cache_write", (full_name, "failed"))
                logger.warning("INC-P2 cache write failed: %s", type(_p2e).__name__)

    async def _cache_price_and_clear_sentinel(self, cache_key: str, price_obj) -> None:
        """Issue #53 — the ONE L1 price write for a RESOLVED price: cache it at
        its source_method-keyed TTL and, when it is GENUINE, delete that key's
        `nogenuine:` sentinel.

        Every genuine-price write site in `_get_price` routes through here
        (`_persist_genuine_price` plus the five sites that bypass it: Zyte
        render-tier, BH-adapter direct hit, iHerb, BH pharmacy, supplement
        page-scrape), so the structural-dead-end claim dies wherever it is
        disproven, not only on one path.

        Invariants:
          * The caller's identity gate (`should_cache_price`) stays OUTSIDE this
            helper — a rejected price never reaches it, so an identity rejection
            can neither cache nor clear the sentinel.
          * Genuineness is `price_service.is_genuine_price` — the SAME predicate
            `price_cache_ttl` branches on. A `converted_usd` / `estimated` /
            unknown-method write caches as before and leaves any sentinel alone
            (it has not disproven anything).
          * Flag OFF -> exactly the single `_cache_set_async` call this replaced,
            same argument, same ordering, nothing else attempted.
          * Fail-open: a Redis-down / raising `delete_cached` is swallowed, same
            convention as the sentinel WRITE path — the sentinel is an
            optimization, never correctness, and must never block a price.
        """
        # INC-P2 P2R-6 (ENABLE_PRICE_NOT_LOST): the L1 entry keeps the time the price
        # was seen; a copy, so the caller's dict is untouched.
        if _ps_mod.price_not_lost_enabled() and isinstance(price_obj, dict) and (
                _ps_mod.P2_SEEN_AT_KEY not in price_obj):
            price_obj = dict(price_obj, **{_ps_mod.P2_SEEN_AT_KEY: _ps_mod.p2_seen_now()})
        await _cache_set_async(cache_key, price_obj, price_cache_ttl(price_obj))
        if not _negcache_genuine_invalidation_enabled():
            return
        if not is_genuine_price(price_obj):
            return
        try:
            await _cache_delete_async(negative_cache_key(cache_key))
        except Exception as e:  # noqa: BLE001 — never let the invalidation break a price
            logger.debug(f"negative-cache invalidation skipped: {e}")

    async def _persist_tier3_estimate(self, cache_key, brand, name, variant,
                                      region, price,
                                      category: Optional[str] = None) -> bool:
        """Issue #54 — the Tier-3 GPT-estimate terminal's cache+persist, made
        CONDITIONAL on not clobbering a genuine price.

        The old terminal was two unconditional statements: a 12h `set_cached`
        (`PRICE_CACHE_TTL // 2`) and a `_save_price_to_db` append. Neither read the
        existing L1 entry. With no single-flight anywhere in `app/`, a second live
        request / the warmer / the nightly eval can resolve the same `cache_key`
        concurrently, and a slow estimate lands ON TOP of a genuine 7d entry that
        was written while the estimate was still in flight — L1 then serves the
        guess, and the appended estimate row also becomes the newest `product_prices`
        row (the L2 half of this issue).

        Guarded: when the L1 entry already holds a genuine-method price THAT THE
        READ PATH WOULD ACTUALLY SERVE, BOTH writes are skipped and the fact is
        logged at INFO. The estimate is still RETURNED to this request (the caller
        is unchanged) — it just doesn't get to overwrite better data for everyone
        else.

        READ PARITY (cache-coherence review of 7dd04c1, finding #3) — "would
        actually serve" is the correction. This guard re-reads the SAME L1 key
        `_get_price` read ~2,200 lines above it, and the first version applied
        NEITHER of that read's two rules:

          * **Identity revalidation.** The read path is
            `if cached and not _cache_price_identity_ok(cached, brand, name,
            category): cached = None` — a poisoned entry whose stored `title`
            does not match the request is dropped on EVERY read and can never be
            served. Blocking the estimate write on such an entry protected
            nothing and left the slot holding a price no one gets, so the guard
            now runs the same predicate: a genuine-method entry blocks the write
            only when it PASSES `_cache_price_identity_ok`; one that fails it
            stands down and the estimate is written as it was pre-#54. That is
            why `category` is threaded in from `_get_price` — the verdict is
            category-sensitive (a cached "iPhone 15 Pro Max 256GB" under an
            "iPhone 15" request passes with no category and FAILS under
            `electronics`), so a guard reading with `category=None` would keep
            re-protecting exactly the entries the read path discards. The
            parameter defaults to None (= today's answer for any other caller);
            `_get_price` is the only one today and it always passes the real
            category. The revalidation itself is fail-SAFE: if it raises, the
            guard keeps protecting (today's behaviour) rather than letting an
            estimate through on an exception.

          * **`price_nocache`.** DELIBERATELY NOT applied, and this is a
            behaviour decision, not an oversight. `_get_price` computes
            `price_nocache = nocache or _price_cache_bust_enabled()` and skips
            the L1 READ so the routing escalation re-runs; the guard still reads
            L1 on that path, so a forced refresh that degrades all the way to a
            Tier-3 estimate can NO LONGER replace a genuine-method L1 entry.
            That is required for the warmer/seed case this issue exists for (a
            `?nocache=true` refresh racing a genuine write is precisely the race)
            and it is what keeps the guard honest: an estimate must never clobber
            a genuine price, whoever asked. The cost is that `nocache` stops being
            one of the two documented poisoned-entry remedies — with this flag ON
            the remedy is the #55 flush (`DELETE /api/v1/text/cache`), which
            removes the entry outright instead of hoping a worse price lands on
            top of it. Pinned by
            `test_nocache_no_longer_replaces_a_genuine_l1_entry_with_an_estimate`.

        #54 x #53 correction — an earlier version of this docstring justified
        leaving the caller's `_record_negative_price_cache` call unconditional with
        "the L1 read in `_get_price` precedes the sentinel read, so the preserved
        genuine entry wins on the next request anyway". That is FALSE beyond the
        7-day L1 window: the sentinel is NEGATIVE_PRICE_CACHE_TTL (30d) and outlives
        the GENUINE_PRICE_CACHE_TTL (7d) entry it defers to at BOTH layers, after
        which the negcache read serves the day-0 estimate for ~23 more days and
        short-circuits the cascade so #53's deleter can never fire. So the caller now
        BRANCHES on this return: it plants the sentinel only when the writes actually
        happened, and logs instead when the guard withheld them (a live genuine price
        is the disproof of a structural dead-end, not evidence for one).

        Flag OFF (`ENABLE_GENUINE_PRICE_CLOBBER_GUARD` unset/false) -> the existing
        L1 entry is never even read, no identity revalidation runs, `category` is
        never touched, and the two original statements run in their original order
        with their original arguments: byte-identical.

        Fail-open: a raising L1 read is swallowed and the write proceeds, because a
        Redis hiccup must never cost us the estimate we already paid GPT for.

        Returns True iff the writes happened. The Tier-3 terminal in `_get_price`
        branches on it to decide whether the `nogenuine:` sentinel may be planted
        (#54 x #53, above)."""
        if genuine_clobber_guard_enabled():
            try:
                existing = await _cache_get_async(cache_key)
            except Exception as e:  # noqa: BLE001 — never let the guard drop a price
                logger.debug(f"tier-3 clobber guard read skipped: {e}")
                existing = None
            if is_genuine_price(existing):
                # Read parity: only an entry the READ path would actually serve
                # may block the write. Fail-SAFE — a raising revalidation keeps
                # the pre-parity behaviour (protect) rather than admitting an
                # estimate over a genuine price on an exception.
                try:
                    _identity_ok = _cache_price_identity_ok(
                        existing, brand, name, category,
                        variant=variant, site="tier3", cache_key=cache_key,
                    )
                except Exception as e:  # noqa: BLE001 — never let it drop the guard
                    logger.debug(f"tier-3 guard identity revalidation skipped: {e}")
                    _identity_ok = True
                if _identity_ok:
                    logger.info(
                        "[PRICE] tier-3 estimate NOT cached for %s: L1 already holds a "
                        "genuine %s price (concurrent write protected)",
                        cache_key, (existing or {}).get("source_method"),
                    )
                    return False
                logger.info(
                    "[PRICE] tier-3 clobber guard STOOD DOWN for %s: the genuine %s L1 "
                    "entry FAILS identity revalidation (cat=%s), so the read path "
                    "discards it on every read — writing the estimate",
                    cache_key, (existing or {}).get("source_method"), category,
                )
        await _cache_set_async(cache_key, price, PRICE_CACHE_TTL // 2)
        self._save_price_to_db(cache_key, brand, name, variant, region, price)
        return True

    def _save_price_to_db(self, cache_key: str, brand: str, name: str, variant: Optional[str], region: str, price: Dict):
        """Fire-and-forget save price to L2 DB.

        B0-B Item 4: wrapped per audit convention 2026-05-22 so DB write
        exceptions WARNING-log via the `_fire_and_forget` done-callback
        instead of silently disappearing.
        """
        from app.services.product_data_service import save_price
        _fire_and_forget(
            save_price(cache_key, brand, name, variant, region, price),
            label="save_price",
        )

    def _deterministic_partial_verdict(
        self,
        comparison: Dict[str, Any],
        scoring_result: Dict[str, Any],
        product_names: List[str],
        tradeoffs: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """F4.4 — synthesize a deterministic verdict from scores for the hard-cap
        partial path so the user never gets an empty recommendation.

        Fills winner_index / winner_declaration / winner_reason from the
        deterministic scores, and key_tradeoff from the loser's strongest dim
        (the F4.2 tradeoff already computed). Merges onto whatever the LLM
        verdict had — never overwrites a present field. Returns a NEW dict.

        M20 #110 — the STRINGS now come from the shared
        `response_builder.deterministic_verdict_fields`; this method keeps only
        the fill-not-overwrite merge semantics. The one behavioural deviation is
        the degenerate `product_names == []` case, where the old inline template
        produced a leading-space `" edges ahead on the overall picture."` and the
        shared helper now yields no reason at all."""
        out = dict(comparison or {})
        winner_index = scoring_result.get("winner_index", 0)
        if not (0 <= winner_index < len(product_names)):
            winner_index = 0
        _fields = deterministic_verdict_fields(
            scoring_result, product_names, tradeoffs or []
        )

        out.setdefault("winner_index", winner_index)
        if not out.get("winner_declaration"):
            out["winner_declaration"] = _fields["winner_declaration"]
        if not out.get("winner_reason") and _fields["winner_reason"]:
            out["winner_reason"] = _fields["winner_reason"]
        # key_tradeoff from the loser's strongest dim (F4.2 tradeoff result).
        if not out.get("key_tradeoff") and _fields["key_tradeoff"]:
            out["key_tradeoff"] = _fields["key_tradeoff"]
        return out

    def _seed_shortcircuit_candidates(
        self,
        full_name: str,
        *,
        kind: str,
        currency: str = "BHD",
        price_dicts: Optional[List[Dict[str, Any]]] = None,
        shopping_region: Optional[str] = None,
    ) -> None:
        """CDE-3 (WS-3) — seed self._price_candidates from a NON-cache short-circuit
        path with the FULL viable candidate set the path observed, NOT just the
        single winner it returned.

        A winner-only seed is a NO-OP (Open Question Q2): a single short-circuit
        price has ONE size, so the pair-level reconcile either passes it through at
        tolerance (seed unused) or needs a DIFFERENT candidate at the common target
        (the winner == cur, so no help). To actually let reconcile_pair_fairness
        re-select a product to the pair's common comparable unit WITHOUT a new
        network call, the WHOLE set the path saw must be retained:
          - Tier-1 Serper Shopping → every showable item in
            self._shopping_items_cache[full_name].
          - Shopify / Algolia → ALL parsed alternates (the caller passes
            price_dicts), not only shop_best/algolia_best.

        Each observed price is normalized to the fan_out candidate shape that
        reselect_to_target_value / _candidate_value read (`value`, `size`,
        `source_method`, `retailer`, `title`, `variant_rank`, `raw_data`=the price
        dict so the genuine source_method survives the is_price_showable gate).
        Every candidate is GATED by is_price_showable (G3 — no sample / estimated /
        retailer-less GPT output enters the re-selection pool). Fail-open: any
        error here must never block a price (mirrors the fan_out seed at the curl/
        render waves). NO new network — pure stash of already-observed data.

        Cache hits are intentionally NOT seeded (documented residual): a cache hit
        observed no live candidate set.
        """
        try:
            # M13-10 — mirror extract_price_from_shopping's honest-label rule: a
            # gl=us fallback region means every price is US-converted even when
            # its string is bare.
            region_is_us_fallback = str(shopping_region or "").lower() in (
                "us_fallback", "us",
            )
            observed: List[Dict[str, Any]] = []
            if kind == "tier1_shopping":
                items = self._shopping_items_cache.get(full_name) or []
                # D03 (ENABLE_DATA_GUARDS_V2, fix-round ruling F1-1): the stash
                # drops a denied Shopping row before its currency, evidence and
                # short-circuit logic, as the front door does (silent here: the
                # front door logged the same pool). Flag read FIRST.
                if data_guards_v2_enabled():
                    items = _drop_denied_shopping_rows(items)
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    price_str = item.get("price")
                    if not price_str:
                        continue
                    # M13-10 — parse the SAME way the main path does: hoist
                    # detect_currency ABOVE the parse and pass (detected,
                    # display_text=True). The bare parse_price_string(price_str)
                    # read 'BHD 12,500' as 12500.0 where the main path reads 12.5
                    # (a 1000x divergence the fairness re-select could then serve).
                    detected = detect_currency(price_str)
                    # W4-1 (ENABLE_SHOPPING_CURRENCY_TRUTH) — mirror steps 1+2
                    # of the front door via the SAME shared helpers, under the
                    # same flag, BEFORE the strict check and the parse: resolve
                    # the display token detect_currency cannot see, and pend a
                    # known non-target ISO code the effective table cannot
                    # convert. Without this the stash would seed "22.500 BD"
                    # as 22500 and "TRY 1.299,00" as 1299 local_bhd — the exact
                    # rows the front door now fixes/pends (the CD-wave-diffs-03
                    # back-door lesson). Flag OFF: skipped, byte-identical.
                    if shopping_currency_truth_enabled() and detected is None:
                        detected = _shopping_display_currency(price_str)
                        if detected is None and _shopping_unconvertible_foreign_iso(
                            price_str, currency
                        ):
                            logger.info(
                                "[SHOPPING_CURRENCY_TRUTH] pend unconvertible %s for %s",
                                _shopping_price_residue(price_str).upper(), full_name,
                            )
                            continue
                    # CD-wave-diffs-03 — mirror the M13-09 strict-shopping
                    # guards (letter-dollar un-detect + unresolved-foreign
                    # signal) via the SHARED admission helper, under the same
                    # flag. Without this, with ENABLE_SHOPPING_STRICT_CURRENCY
                    # ON the front door (extract_price_from_shopping) pends a
                    # foreign-currency row while this stash still seeds it —
                    # and reconcile_pair_fairness could re-select and SHIP the
                    # exact mislabelled price the flag exists to pend. Flag
                    # OFF: skipped, byte-identical to the M13-10 parse parity.
                    if shopping_strict_currency_enabled() and (
                        shopping_strict_currency_pend(price_str, detected, currency)
                    ):
                        continue
                    # PC2 (ENABLE_SHOPPING_BARE_NUMBER_REFUSAL, read FIRST): the SAME
                    # shared bare-number rule as the front door (the CD-wave-diffs-03
                    # lesson). The tier1_shopping branch runs only after a GENUINE
                    # Tier-1 win, which a US-leg list cannot produce, so this is
                    # unreachable from a US-leg list today; kept for parity
                    # (ORCH-PC2-C (iii)). Silent, like D03 and STRICT here.
                    if shopping_bare_number_refusal_enabled() and (
                        shopping_bare_number_refused(price_str, shopping_region)
                    ):
                        continue
                    amount = parse_price_string(
                        price_str, detected, display_text=True,
                    )
                    if amount is None or amount <= 0:
                        continue
                    item_converted = region_is_us_fallback or bool(
                        detected and detected != currency
                    )
                    if detected and detected != currency:
                        amount = _convert_to_bhd(amount, detected)
                        if currency != "BHD":
                            rate = _convert_to_bhd(1.0, currency)
                            if rate > 0:
                                amount = amount / rate
                    title = item.get("title", "") or ""
                    # CDE-3 accuracy gate (WS-3 reviewer fix) — retain ONLY listings
                    # that are a genuine SKU match for the product. is_price_showable
                    # (below) checks PRICE plausibility, NOT SKU match, so without
                    # this a wrong-variant ("iPhone 15 Pro Max" under "iPhone 15") /
                    # accessory alternate could enter the re-selection pool and be
                    # re-selected to a target size as a wrong-SKU price.
                    if not shopping_listing_matches(full_name, title):
                        continue
                    retailer = item.get("source", "") or ""
                    sizes = extract_sizes_ml(title)
                    size = (sorted(sizes)[0] + "ml") if sizes else None
                    # honest label: gl=string-converted -> converted_usd, else
                    # native local_bhd (matches extract_price_from_shopping).
                    source_method = "converted_usd" if item_converted else "local_bhd"
                    # W4-1 step 3 — local_bhd requires HOST evidence; the SAME
                    # shared predicate the front door consults (the loop's ask
                    # ``currency`` scopes its Bahrain vocabulary — rework ruling
                    # R1), so a google-linked row can never be seeded genuine by
                    # the back door.
                    if shopping_currency_truth_enabled() and source_method == "local_bhd":
                        _no_evidence: List[str] = []
                        if not _shopping_bh_host_evidence(
                            item.get("link"), ask_currency=currency, reason_out=_no_evidence,
                        ):
                            logger.info(
                                "[SHOPPING_CURRENCY_TRUTH] relabel local_bhd->converted_usd "
                                "host=%s reason=%s for %s",
                                extract_domain(item.get("link") or ""),
                                _no_evidence[0] if _no_evidence else "no_bh_evidence",
                                full_name,
                            )
                            source_method = "converted_usd"
                    # W4-2 — the SAME split the front door applies, same flag
                    # (the shared splitter). Flag OFF: today's url, no key.
                    _discovery: Optional[str] = None
                    if shopping_discovery_url_split_enabled():
                        _url, _discovery = _shopping_split_discovery_url(
                            item.get("link"), retailer, full_name,
                        )
                    else:
                        _url = item.get("link") or build_retailer_url(retailer, full_name)
                    observed.append({
                        "amount": round(amount, 2),
                        "currency": currency,
                        "source_method": source_method,
                        "retailer": retailer,
                        "url": _url,
                        "title": title,
                        "size": size,
                        **({"_discovery_url": _discovery} if _discovery else {}),
                    })
            elif kind == "price_dicts":
                for p in (price_dicts or []):
                    if not isinstance(p, dict) or not p.get("amount"):
                        continue
                    observed.append(dict(p))
            else:  # unknown kind — nothing to seed
                return

            seeded: List[Dict[str, Any]] = []
            for price in observed:
                # G3 — only a showable (genuine/converted, real retailer, non-
                # sample, passes the is_implausible_* accuracy guards) price enters
                # the re-selection pool.
                if not is_price_showable(full_name, price):
                    continue
                seeded.append({
                    "value": price.get("amount"),
                    "size": price.get("size"),
                    "source_method": price.get("source_method") or "",
                    "retailer": price.get("retailer"),
                    "title": price.get("title"),
                    "variant_rank": float(price.get("variant_rank", 0) or 0),
                    "raw_data": price,
                })
            if seeded:
                self._price_candidates.setdefault(full_name, []).extend(seeded)
        except Exception:  # noqa: BLE001 — retention must never block a price
            pass

    def _record_negative_price_cache(
        self, cache_key: str, price: Dict, guard_rejected: bool = False,
        transient_discovery: bool = False, discovery_degraded: bool = False,
        category: Optional[str] = None,
    ) -> None:
        """Task 1.3 — record a structural genuine-BH dead-end so the next call
        skips the expensive Tier-1.5 scrape cascade.

        Called only at the NON-genuine terminals (converted_fallback / Tier-3
        estimate) — the full discovery+scrape ran and found no genuine BH price.
        Gated on `should_negative_cache` (defense-in-depth: never sentinel a
        genuine price or a validation rejection). Stores the resolved non-genuine
        result so the sentinel hit can serve it directly. Fail-open: a Redis
        error is swallowed (the sentinel is an optimization, not correctness).

        CDE-4 (WS-3) — `guard_rejected`: when a REAL candidate was DROPPED this
        request by an accuracy guard (is_implausible_high_value_price /
        is_implausible_low_fragrance_price — a wrong-cheap accessory / sample
        leak), the estimate that follows is NOT a structural dead-end; it's a
        transient guard reject. 30d-sentineling it would suppress a later-correct
        PDP for 30 days. So the TTL is capped to 24h (PRICE_CACHE_TTL) — the cascade
        re-runs on the next request after the short burst, and G1 is preserved
        (no fabrication, just a re-run). The converted_usd path is untouched
        (should_negative_cache returns False for converted_usd — SF-1 exempt — so
        this flag never affects it).

        Codex HIGH-3 — `transient_discovery`: when a category's
        ``mechanism="sitemap"`` discovery index is still COLD (cron OFF / not yet
        built / TTL-expired), a Tier-3 estimate is likewise TRANSIENT — a later
        off-clock index build can resolve the product's PDP to a genuine
        ``page_scrape_jsonld`` price. 30d-sentineling it would freeze the estimate
        for 30 days even after the index becomes available. So, exactly like
        `guard_rejected`, the TTL is capped to 24h (PRICE_CACHE_TTL) — the cascade
        re-resolves to genuine once the cron warms. Either flag triggers the cap.

        Codex RE-REVIEW HIGH-3 (read-side invalidation) — `category`: the
        `transient_discovery` TTL cap only fires when the cron is ON
        (`sitemap_discovery_is_cold` is cron-gated). With the cron OFF at write time
        (the ship default), the estimate gets the FULL 30d TTL — and once the cron is
        later enabled and warms the index, that 30d sentinel keeps being served (the
        negcache read short-circuits BEFORE the adapters), so the genuine price never
        resolves for up to 30 days. To fix that WITHOUT 24h-thrashing the structural
        tail while the cron is off, we STAMP the RAW cold sitemap domains onto a COPY
        of the cached value (`sitemap_unbuilt_domains` — NOT cron-gated). The negcache
        READ then invalidates the sentinel the moment any stamped domain's index
        becomes built (`sitemap_domains_now_built`), re-resolving to genuine. The 30d
        TTL is otherwise preserved (no scrape burn while the cron is off).

        R4 (KPI Wave A, recon_cascade) — `discovery_degraded`: when EVERY Tier-1.5
        Serper discovery result errored this request (depleted/dead key — the
        cascade ran BLIND, so "no genuine found" is evidence of the OUTAGE, not of
        a structural gap), the estimate is TRANSIENT exactly like the two flags
        above: TTL capped to 24h so a Serper recovery re-resolves genuine instead
        of the outage estimate staying frozen for 30 days. A legitimately-empty
        discovery WITHOUT error keys never sets it (stays structural, 30d).
        """
        try:
            if not should_negative_cache(price):
                return
            ttl = (
                PRICE_CACHE_TTL
                if (guard_rejected or transient_discovery or discovery_degraded)
                else NEGATIVE_PRICE_CACHE_TTL
            )
            neg_value = price
            if category:
                # RAW cold sitemap domains (NOT cron-gated) — stamp them onto a COPY
                # so the returned `price` dict the caller keeps using is untouched.
                # The READ-side invalidation (sitemap_domains_now_built) re-resolves
                # to a genuine price the moment any stamped domain's index warms.
                cold = sitemap_unbuilt_domains(category)
                if cold:
                    neg_value = dict(price)
                    neg_value["_sitemap_cold_domains"] = cold
            set_negative_cache(
                negative_cache_key(cache_key), neg_value, ttl
            )
        except Exception as e:  # noqa: BLE001 — never let the optimization break a resolution
            logger.debug(f"negative-cache write skipped: {e}")

    def _track_gpt_cost(self, usage: dict):
        """Track real GPT cost from token usage."""
        # S81-03 (ENABLE_LLM_LEDGER_V2), the unit's only hunk in this file: ON, the
        # call is priced from the bound ledger entry it came from (None -> the base
        # estimate below); a non-dict usage takes the base lines and raises as at base.
        from app.services import llm_pricing as _llm_pricing
        cost = None
        if _llm_pricing.llm_ledger_v2_enabled() and isinstance(usage, dict):
            try:
                cost = _llm_pricing.tracked_call_cost_usd(usage)
            except Exception as _exc:  # noqa: BLE001 -- telemetry never breaks a compare
                logger.warning("[LLM-LEDGER] track failed type=%s -- base value", type(_exc).__name__)
                cost = None
        if cost is None:
            prompt_tokens = usage.get("prompt_tokens", 0) or 0
            completion_tokens = usage.get("completion_tokens", 0) or 0
            cost = (prompt_tokens * 0.15 / 1_000_000) + (completion_tokens * 0.60 / 1_000_000)
        self.total_cost += cost
        self.api_calls += 1
        self.gpt_calls += 1

    def _track_serper_cost(self):
        """Track a single Serper API call."""
        self.total_cost += 0.001
        self.api_calls += 1
        self.serper_calls += 1

    def _track_cost_amount(self, amount: float):
        """Track a generic cost amount (used by Tier 1.5 cascade)."""
        self.total_cost += amount

    def _format_review_search_results(self, results: Dict, retailer_ratings: List[Dict]) -> str:
        return format_review_search_results(results, retailer_ratings)


# ============================================
# GCC REGIONAL PRICING
# ============================================

def _regional_prices_category_enabled() -> bool:
    """ENABLE_REGIONAL_PRICES_CATEGORY (default OFF — ships DORMANT).

    ``get_regional_prices`` (the resolver behind the public
    ``GET /api/v1/text/prices/{product}``) fans out six ``_get_price`` calls
    WITHOUT ``category``, so every region resolves under that parameter's
    ``"other"`` default while the compare path resolves the same product under
    its real category. That default drives three things inside ``_get_price``:
    ``set_resolved_price_category`` (the per-task ContextVar every downstream
    extractor reads), ``build_size_aware_price_cache_key(..., category=...)``,
    and every ``should_cache_price(..., category)`` WRITE gate — whose
    electronics accessory veto (``price_service`` ``_is_device_accessory``)
    only fires when the category actually says ``electronics``. Under
    ``"other"`` that veto is inert, so a charger/case listing resolved under a
    phone query can be banked into the same keyspace compare later reads.

    Flag ON: the category already inferred for the DISPLAY gate lower down is
    hoisted above the fan-out and threaded into all six calls (coerced to the
    parameter's own ``"other"`` default, since ``_infer_category_from_query``
    returns ``Optional[str]``). This makes the write gate STRICTER on this
    endpoint and aligns its key construction with compare's.

    Side effect, ON only: for an electronics query carrying a bare cellular
    generation ("5G"), ``size_variant_token(text, category)`` now drops that
    token, so the resolved key changes for that narrow class. Previously
    written ``other``-keyed entries are simply orphaned and expire on their own
    TTL — no migration.

    Flag OFF: ``category`` is not passed at all (not even as ``"other"``), so
    the call is byte-identical to today's, and the display gate still receives
    the raw ``Optional[str]`` inference it receives today. Read PER CALL from
    os.getenv (the ``price_service.exact_gate_enabled`` idiom), never cached at
    import.
    """
    return os.getenv("ENABLE_REGIONAL_PRICES_CATEGORY", "false").strip().lower() in (
        "true", "1", "yes", "on",
    )


async def get_regional_prices(
    brand: str, name: str, variant: Optional[str], search_query: str
) -> Dict[str, Any]:
    """Get prices across all GCC regions in parallel."""
    service = StructuredComparisonService()
    # CORRECTNESS (#56) — one inference per call, hoisted ABOVE the fan-out so the
    # resolve path and the display gate below agree on the category. Flag ON threads
    # it into _get_price so this endpoint's cache key + should_cache_price write gate
    # match the compare path's; flag OFF passes nothing (byte-identical call).
    _category = _infer_category_from_query(search_query)
    _resolve_kwargs: Dict[str, Any] = (
        {"category": _category or "other"}
        if _regional_prices_category_enabled()
        else {}
    )
    tasks = []
    for region in GCC_REGIONS.keys():
        tasks.append(
            service._get_price(brand, name, variant, region, search_query, **_resolve_kwargs)
        )
    results = await asyncio.gather(*tasks, return_exceptions=True)
    regional = {}
    best_price = None
    best_region = None
    # CORRECTNESS — this public endpoint (GET /text/prices/{product}) is a SECOND
    # response surface; apply the SAME fail-closed exact backstop the compare
    # chokepoints use, so an OOS / non-PDP-url / non-exact resolved price is PENDED
    # here too (it must never ship its amount just because it bypassed compare).
    # NOTE: `_category` above is deliberately the RAW Optional[str] here — the display
    # gate must keep receiving exactly the value it receives today, `None` included.
    for region, result in zip(GCC_REGIONS.keys(), results):
        if isinstance(result, Exception):
            regional[region] = None
            continue
        if (
            isinstance(result, dict)
            and result.get("unavailable") is not True
            and not is_price_showable(search_query, result, _category, enforce_correctness=True)
        ):
            result = make_pending_price(
                currency=(result.get("currency") if isinstance(result, dict) else None) or "BHD",
                reason="pending_genuine",
                size=result.get("size") if isinstance(result, dict) else None,
            )
        elif _discovery_url_of(result) and exact_gate_enabled():
            # W4-2 — this route ships the raw `_get_price` dict (no
            # public_price_view), so drop the private `_discovery_url` here under
            # the exact gate, as public_price_view does on the compare surfaces.
            # Only a split row carries the key (flag OFF: never reached). A copy,
            # never an in-place pop on a dict the cascade may still hold.
            result = {k: v for k, v in result.items() if k != "_discovery_url"}
        regional[region] = result
        if isinstance(result, dict) and result.get("amount"):
            amount_bhd = _convert_to_bhd(result["amount"], result.get("currency", "BHD"))
            if best_price is None or amount_bhd < best_price:
                best_price = amount_bhd
                best_region = region
    return {"regional_prices": regional, "best_region": best_region, "best_price_bhd": best_price}


# ============================================
# FACTORY
# ============================================

def get_comparison_service() -> StructuredComparisonService:
    """Create a new comparison service instance per request."""
    return StructuredComparisonService()
