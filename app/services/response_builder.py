"""Response Builder — builds the full comparison response dict.

Extracted from duplicated response assembly code in compare_from_text()
and compare_from_text_streaming().
"""
import copy
import logging
import os
import unicodedata
from datetime import datetime
from typing import Optional, List, Dict, Any

from app.services.scoring_service import (
    MISSING_SCORE,
    build_dimensions_v2,
    calibrate_score,
    compute_confidence,
    confidence_single_computation_enabled,
    count_missing_dim_cells,
    dim_winner_truth_enabled,
)
from app.services.text_sanitize import has_score_internals, strip_score_internals, scrub_review_summary
# INC-RT1 (ENABLE_RESULT_TEXT_TRUTH): the shared display-name builder gives the masking forms.
from app.services.text_sanitize import dedup_brand_name
# B1 (S80, ENABLE_RESULT_STATUS_METADATA): the pure predicates; the flag is read per call.
from app.services.result_gate import STATUS_SUPPORTED, assess_result, result_status_metadata_enabled, result_gate_enabled
# S81-03 (ENABLE_LLM_LEDGER_V2): the leaf by module attribute (ruling BL4); the flag is read per call.
from app.services import llm_pricing as _llm_pricing
# D08 (ENABLE_JSONLD_RATING): the stdlib leaf by module attribute; the flag is read per call.
from app.services import jsonld_widen as _jsonld_widen
# S81-11b (ENABLE_RESULT_AGGREGATES): the stdlib-only leaf by module attribute; the flag is read per call.
from app.services import kb_serve as _kb_serve
# S81-18b (ENABLE_STORE_LABEL): the label-table leaf by module attribute; the flag is read per call.
from app.services import store_labels as _store_labels

logger = logging.getLogger(__name__)


# Bundle C § 1b diagnostic flag — gated on DEBUG_STAGE_TIMINGS=true so
# the factual_verdict None-emit hook adds zero overhead in production.
# Cached at process init; tests reset via monkeypatch on _FACTUAL_VERDICT_DIAG_FLAG.
_FACTUAL_VERDICT_DIAG_FLAG = None


def _factual_verdict_diag_enabled() -> bool:
    global _FACTUAL_VERDICT_DIAG_FLAG
    if _FACTUAL_VERDICT_DIAG_FLAG is None:
        _FACTUAL_VERDICT_DIAG_FLAG = (
            os.environ.get("DEBUG_STAGE_TIMINGS", "false").lower() == "true"
        )
    return _FACTUAL_VERDICT_DIAG_FLAG


def _compute_cache_observability(
    product_data: Optional[List[Dict[str, Any]]],
) -> Dict[str, bool]:
    """Faithful-Results Task 1.6 — per-response cache hit-rate signal.

    Returns `{cache_hit, genuine_from_cache}`:
      - `cache_hit`: True iff ANY product's price was served from cache
        (price `_cached` truthy).
      - `genuine_from_cache`: True iff a GENUINE-BH price (a
        `_GENUINE_BH_SOURCE_METHODS` method) was served from cache — the dial
        that proves the warmer serves genuine prices at $0 instead of
        re-scraping them.

    Defensive: price may be None / missing source_method / a pending shape.
    """
    out = {"cache_hit": False, "genuine_from_cache": False}
    if not product_data:
        return out
    try:
        from app.services.price_service import _GENUINE_BH_SOURCE_METHODS
    except Exception:  # noqa: BLE001 — never let the import break response build
        _GENUINE_BH_SOURCE_METHODS = frozenset()
    for p in product_data:
        price = (p or {}).get("price")
        if not isinstance(price, dict):
            continue
        if not price.get("_cached"):
            continue
        out["cache_hit"] = True
        sm = (price.get("source_method") or "").lower()
        if sm in _GENUINE_BH_SOURCE_METHODS and "converted" not in sm and "estimate" not in sm:
            out["genuine_from_cache"] = True
    return out


# --------------------------------------------------------------------------- INC-P2
# PRICE-NOT-LOST (ENABLE_PRICE_NOT_LOST, default OFF, read per call). Function-local
# price_service imports only (the AST import census). The wire helpers return None
# with the flag OFF or on any fault, so the build ships the flag-OFF body.
def _p2_wire_prices(product_data: Any, category_used: str, region: str) -> Optional[List[Any]]:
    """Per product (view, best_price, retailer, state) for the wire copies, flag ON."""
    from app.services import price_service as _ps
    if not _ps.price_not_lost_enabled():
        return None
    try:
        from app.services.exchange_rate_service import get_region_currency
        region_currency = get_region_currency(region).upper()
        region_guard_on = _ps.region_currency_guard_enabled()
        cap = _ps.price_size_cap()
        return [_ps.p2_wire_price(pd, category_used, region_currency, region_guard_on, cap)
                for pd in product_data]
    except Exception as exc:  # noqa: BLE001 - the flag-OFF body ships instead
        logger.warning("INC-P2 p2 wire skipped: %s", type(exc).__name__)
        return None


def _p2_pair_marker(product_data: Any, category_used: str, wire: List[Any]) -> Optional[Dict[str, Any]]:
    """metadata.pair_price_sizes for a fragrance pair of exactly two (flag ON)."""
    try:
        from app.services import price_service as _ps
        if len(product_data) == 2 and _ps._p2_is_fragrance(category_used):
            return _ps.pair_price_sizes([w[0] for w in wire])
    except Exception as exc:  # noqa: BLE001
        logger.warning("INC-P2 p2 marker skipped: %s", type(exc).__name__)
    return None


def _p2_alias_products(product_data: Any, wire: List[Any]) -> List[Any]:
    """The legacy `products` alias under the flag: shallow copies with the wire
    price (and best_price / retailer where the key exists), every _p2 key dropped."""
    out = []
    for i, pd in enumerate(product_data):  # wire was built from product_data: same length
        view, best_price, retailer, _state = wire[i]
        copy_ = {k: v for k, v in pd.items() if not str(k).startswith("_p2")}
        copy_["price"] = dict(view) if isinstance(view, dict) else view
        if "best_price" in copy_:
            copy_["best_price"] = best_price
        if "retailer" in copy_:
            copy_["retailer"] = retailer
        out.append(copy_)
    return out


def _p2_strip_private(product_data: Any) -> Any:
    """INC-P2 F1 (UNFLAGGED, keyed on the keys themselves): the legacy alias when the
    wire copies were not built. product_data itself when no product carries a _p2 key
    (always so with the flag OFF); else shallow copies without them, so product_data
    keeps the projection for any later build."""
    try:
        if not any(isinstance(pd, dict) and any(str(k).startswith("_p2") for k in pd)
                   for pd in product_data or []):
            return product_data
        return [{k: v for k, v in pd.items() if not str(k).startswith("_p2")}
                if isinstance(pd, dict) else pd for pd in product_data]
    except Exception:  # noqa: BLE001 - the alias is never lost
        return product_data


def _p2_token(value: Any, limit: int) -> str:
    """A log-safe single token: whitespace -> '_', '=' dropped, cut to `limit`."""
    text = "_".join(str(value).split()).replace("=", "")
    return text[:limit] or "none"


def _p2_price_outcome(product_data: Any, wire: Optional[List[Any]], guard_diag: Any) -> None:
    """INC-P2 P2-11 / P2R-11 / P2R-21: ONE `PRICE_OUTCOME` INFO line per product per
    build. UNFLAGGED and log-only: each line is built and emitted inside its own
    guard, reads only the request trace / miss ledger and the product dicts, and
    never touches the body. Names and numbers only: the retailer host, never a URL
    path or query; no user, device or request-header value."""
    for slot, pd in enumerate(product_data or []):
        try:
            from app.services import price_service as _ps
            from urllib.parse import urlsplit
            price = pd.get("price") if isinstance(pd, dict) else None
            stash = pd.get("_p2_shown_price") if isinstance(pd, dict) else None
            view, state = (wire[slot][0], wire[slot][3]) if wire else (price, "none")
            shown = (isinstance(view, dict) and view.get("unavailable") is not True
                     and isinstance(view.get("amount"), (int, float)))
            src = stash if isinstance(stash, dict) else (price if isinstance(price, dict) else {})
            name = str((pd.get("full_name") or pd.get("name") or "") if isinstance(pd, dict) else "")
            trace = _ps.price_trace_get() or {}
            noted = (trace.get("reconcile") or {}).get(slot)
            if state != "none":
                reconcile = state
            elif isinstance(stash, dict):
                reconcile = "projected"
            elif noted:
                reconcile = noted
            elif isinstance(price, dict) and price.get("reason") == "size_mismatch":
                reconcile = "pend"
            else:
                reconcile = "unknown"
            if id(src) in (trace.get("parked") or set()):
                origin = "parked_on_timeout"
            elif id(src) in (trace.get("recovered") or set()):
                origin = "recovered_on_timeout"
            elif src.get("_cache_source") == "db":
                origin = "cache_l2"
            elif src.get("_cache_source") == "kb":
                origin = "kb"
            elif src.get("_cached") is True:
                origin = "cache_l1"
            elif src.get("_cached") is False:
                origin = "live"
            else:
                origin = "none"
            amount = src.get("amount") if (shown or state == "offsize_held") else None
            url = src.get("url") if isinstance(src.get("url"), str) else ""
            # F7 (corr m4): every key the notes are written under for this product.
            keys = _ps.p2_ledger_names(pd) or [name]
            miss = _ps.price_miss_summary(keys)
            cache_write = next((v for v in (((trace.get("cache_write") or {}).get(k)) for k in keys) if v), None)
            display_rule = "none"
            for diag in guard_diag or []:
                if isinstance(diag, dict) and diag.get("product_index") == slot:
                    display_rule = diag.get("reason") or "none"
            pend_reason = (price.get("reason") or "none") if (
                isinstance(price, dict) and price.get("unavailable") is True) else "none"
            size = _ps.listing_size_ml(src) if src else None
            rejected = ",".join("%s=%d" % kv for kv in sorted(miss["rejected"].items())) or "none"
            examples = "|".join(_p2_token(t, 60) for t in miss["examples"].get(miss["miss_rule"], [])) or "none"
            logger.info(
                "PRICE_OUTCOME slot=%d product=%s shown=%s amount=%s currency=%s size_ml=%s method=%s "
                "retailer=%s marketplace=%d origin=%s race=%s race_ms=unknown reconcile=%s pend_reason=%s "
                "display_rule=%s miss=%s miss_host=%s miss_status=%s miss_rule=%s fam=%s rejected=%s "
                "examples=%s cache_write=%s cap=%s host=%s",
                slot, _p2_token(name, 60), "yes" if shown else "no",
                ("%.3f" % amount) if isinstance(amount, (int, float)) else "none",
                _p2_token(src.get("currency") or "none", 8), size if size else "none",
                _p2_token(src.get("source_method") or "none", 40),
                _p2_token(src.get("retailer") or "none", 30),
                1 if _ps.is_auction_marketplace_seller(src.get("retailer"), url) else 0,
                origin, "timeout" if miss["miss"] == "timed_out" else "unknown", reconcile,
                _p2_token(pend_reason, 40), _p2_token(display_rule, 40), miss["miss"],
                _p2_token(miss["miss_host"], 80), _p2_token(miss["miss_status"], 20),
                _p2_token(miss["miss_rule"], 40), miss["fam"], rejected, examples,
                _p2_token(cache_write or "none", 40),
                "price_size" if _ps.price_size_cap() else "none",
                (urlsplit(url).hostname or "none") if url else "none",
            )
        except Exception:  # noqa: BLE001 - a log line never touches the body
            pass


def _safe_review_praise(pd: Dict[str, Any]) -> Optional[str]:
    """Synthesized review praise for a product's reviews, fail-soft to None.
    Faithful-Results Phase 5 (Contract 2). Never raises."""
    try:
        from app.services.review_service import build_review_praise
        rv = (pd or {}).get("reviews")
        # W4-12 (F2) — the praise is RENDERED; build it from the scrubbed
        # review_summary (a copy — the caller's reviews dict is never mutated).
        if isinstance(rv, dict) and isinstance(rv.get("review_summary"), dict):
            rv = {**rv, "review_summary": scrub_review_summary(rv["review_summary"])}
        return build_review_praise(rv)
    except Exception:  # noqa: BLE001 — praise is additive; never break the response
        return None


def _safe_category_profile(pd: Dict[str, Any], category_used: str) -> Dict[str, Any]:
    """Contract-1 category_profile for a product, fail-soft to an empty block.

    Prefers the per-product `category`; falls back to the response-level
    `category_used` so BOTH products key the SAME schema (symmetry — no blank
    second product from a category mismatch). Never raises."""
    try:
        from app.services.extraction_service import build_category_profile
        pdd = pd or {}
        cat = pdd.get("category") or category_used
        return build_category_profile(cat, pdd.get("specs"))
    except Exception:  # noqa: BLE001 — additive; never break the response
        return {"category": category_used or "other", "fields": []}


def _factual_verdict_present_in_scoring_v2(scoring_v2: Dict[str, Any]) -> bool:
    """Return True iff scoring_v2 has a factual_verdict with line1 or line2.
    Used by the § 1b diagnostic and patchable from tests to simulate the
    post-A.3.2 populated state."""
    fv = scoring_v2.get("factual_verdict") if isinstance(scoring_v2, dict) else None
    if not isinstance(fv, dict):
        return False
    return bool(fv.get("line1")) or bool(fv.get("line2"))


def _gpt_winner_lever_enabled() -> bool:
    """S3 intervention #2 flag reader (default OFF). Read live so a Railway flip
    / monkeypatch takes effect without a restart."""
    return os.environ.get("ENABLE_GPT_WINNER", "").strip().lower() in (
        "1", "true", "yes", "on",
    )


def _honest_partial_scoring_enabled() -> bool:
    """W4-4 / PO-VERDICT-TRUTH-02 flag reader (default OFF). Read live so a
    Railway flip / monkeypatch takes effect without a restart."""
    return os.environ.get("ENABLE_HONEST_PARTIAL_SCORING", "").strip().lower() in (
        "1", "true", "yes", "on",
    )


def single_verdict_margin_enabled() -> bool:
    """W4-12 / PO-VERDICT-TRUTH-14 flag reader (default OFF). Read live so a
    Railway flip / monkeypatch takes effect without a restart."""
    return os.environ.get("ENABLE_SINGLE_VERDICT_MARGIN", "").strip().lower() in (
        "1", "true", "yes", "on",
    )


def _calibrated_gap(scoring_result: Dict[str, Any]) -> int:
    """W4-12 — the PRE-nudge calibrated gap between the two overall scores
    (an exact calibrated tie -> 0). Same extraction as `_build_scoring_v2`."""
    sr = scoring_result or {}
    raw_a = sr.get("scores", {}).get("product_0", {}).get("overall", 50)
    raw_b = sr.get("scores", {}).get("product_1", {}).get("overall", 50)
    return abs(calibrate_score(raw_a) - calibrate_score(raw_b))


def _scoring_overall_absent(scoring_result: Dict[str, Any]) -> bool:
    """W4-4 — True when the scorer never produced BOTH products' `overall`, i.e.
    when _build_scoring_v2's `, 50)` defaults would fabricate a score. Pure, no
    env read."""
    scores = (scoring_result or {}).get("scores")
    if not isinstance(scores, dict) or not scores:
        return True
    for key in ("product_0", "product_1"):
        entry = scores.get(key)
        if not isinstance(entry, dict) or entry.get("overall") is None:
            return True
    return False


def _winner_prose_reconcile_enabled() -> bool:
    """M20 #110 flag reader (default OFF). Read live so a Railway flip /
    monkeypatch takes effect without a restart.

    ON: on a scoring-vs-GPT winner disagreement the three verdict strings are
    REPLACED by the deterministic template (`deterministic_verdict_fields`).
    OFF: the unflagged safety repair in `reconcile_winner_prose` still runs —
    the shipped winner is never NAMED or PRAISED as the loser — but GPT's
    surviving reason text is kept."""
    return os.environ.get("ENABLE_WINNER_PROSE_RECONCILE", "").strip().lower() in (
        "1", "true", "yes", "on",
    )


def _deterministic_winner_reasons(winner_name: str) -> tuple:
    """W4-12 (R8) — the two deterministic winner-reason templates
    `deterministic_verdict_fields` writes: ("edges ahead" when both overalls
    are numeric, "leads" otherwise). Single source for that function and for
    `scrub_verdict_prose`'s own-text exclusion (our replacement text is never
    counted as a GPT scrub)."""
    return (
        f"{winner_name} edges ahead on the overall picture.",
        f"{winner_name} leads on the overall picture.",
    )


def deterministic_verdict_fields(
    scoring_result: Dict[str, Any],
    product_names: List[str],
    tradeoffs: List[Dict[str, Any]],
) -> Dict[str, str]:
    """M20 #110 — the three user-facing verdict strings for the DETERMINISTIC
    winner. Pure; no merge semantics (the caller decides fill vs overwrite).

    Score-safe by construction: the margin stays in a debug log and never
    reaches the prose (the partial-verdict template leaked one once — see the
    comment kept at `_deterministic_partial_verdict`).

    This is the SINGLE source of these f-strings. It backs both
    `structured_comparison_service._deterministic_partial_verdict` (fill-only)
    and `reconcile_winner_prose` (overwrite, flag-gated); a second copy would
    drift. It lives here because `structured_comparison_service` imports
    `response_builder` at module level, never the reverse.
    """
    scores = (scoring_result or {}).get("scores") or {}
    names = list(product_names or [])
    winner_index = (scoring_result or {}).get("winner_index", 0)
    if isinstance(winner_index, bool) or not isinstance(winner_index, int):
        winner_index = 0
    if not (0 <= winner_index < len(names)):
        winner_index = 0
    winner_name = names[winner_index] if names else ""
    w_overall = (scores.get(f"product_{winner_index}") or {}).get("overall")
    l_overall = (scores.get(f"product_{1 - winner_index}") or {}).get("overall")

    out = {"winner_declaration": winner_name, "winner_reason": "", "key_tradeoff": ""}
    if winner_name:
        _edges_ahead, _leads = _deterministic_winner_reasons(winner_name)
        if isinstance(w_overall, (int, float)) and isinstance(l_overall, (int, float)):
            # margin retained for logging ONLY — never surfaced in user-facing text.
            logger.debug(
                "[PARTIAL_VERDICT] %s qualitative win (margin=%s)",
                winner_name, round(abs(w_overall - l_overall), 1),
            )
            out["winner_reason"] = _edges_ahead
        else:
            out["winner_reason"] = _leads
    if tradeoffs:
        lw = (tradeoffs[0] or {}).get("loser_wins") or {}
        dim = lw.get("dimension")
        loser_name = lw.get("product")
        if dim and loser_name:
            dim_label = str(dim).replace("_score", "").replace("_", " ")
            out["key_tradeoff"] = f"{loser_name} stays competitive on {dim_label}."
    return out


def reconcile_winner_prose(
    comparison: Dict[str, Any],
    scoring_result: Dict[str, Any],
    product_names: List[str],
    tradeoffs: List[Dict[str, Any]],
) -> int:
    """M20 #99 + #110 — THE winner chokepoint. Resolves the SHIPPED winner index
    and, when the deterministic winner disagrees with GPT's, repairs
    `comparison` IN PLACE so no winner-facing string can name or praise the
    losing product. Returns the resolved index.

    Two layers, deliberately shipped differently:

    * UNFLAGGED (always): the BC `comparison["winner_index"]` alias is
      re-indexed, and ALL THREE GPT verdict strings are dropped — the
      declaration (so `overview.winner.name` falls back to the deterministic
      product name), the key_tradeoff (written from the INVERTED orientation —
      it frames the shipped winner as the runner-up) and the winner_reason
      (replaced by `_QUALITATIVE_WINNER_REASON`). Shipping the losing product's
      name is indefensible; it must not wait on a flag flip. Only rows that are
      ALREADY self-contradictory are touched.
    * `ENABLE_WINNER_PROSE_RECONCILE` (default OFF): additionally restores a
      real key_tradeoff and a dimension-aware reason from the deterministic
      template instead of the bare qualitative fallback. That is a user-facing
      copy change on the core surface, so it ships dark and canaries alone.

    WHY THE REASON IS DROPPED UNCONDITIONALLY, not on a loser-name containment
    check (which is what this repair shipped first): on a mismatch GPT wrote
    `winner_reason` to justify ITS winner, so by construction it is an argument
    for the LOSER — there is no case where it legitimately argues for the
    shipped winner. Containment is a weak proxy for that: `extraction_service`
    caps the field at 20 words (`:953`, `:983`) while a full product name runs
    5-6, so the model is structurally pushed AWAY from the string the check
    looks for. Measured, 4 of 5 realistic phrasings evaded it (pronoun, short
    name, brand fragment and subject-free praise all shipped verbatim) — worst
    is the pronoun form, where dropping the declaration re-points the dangling
    "It" at the shipped winner and silently converts praise of the loser into
    praise of the winner. Pinned by
    `tests/test_response_builder_winner_card_consistency.py`.

    IDEMPOTENT: after a repair the indices agree, so a second call is a no-op
    (the streaming path calls it before the SSE `verdict` emit and
    `build_comparison_response` calls it again on the same dict — the
    WINNER_INDEX_MISMATCH warning therefore still fires exactly once per
    request, which is the only telemetry on how often this happens).
    """
    _scoring_winner = (scoring_result or {}).get("winner_index")
    _gpt_winner = (comparison or {}).get("winner_index", 0)
    # NORMALIZE before comparing. `comparison` is the RAW parsed model JSON —
    # `extraction_service` returns it as-is and `ComparisonResult`
    # (app/models/product_schema.py:140) is never applied to this dict — so a
    # JSON `null` or a quoted "0" arrives untouched. A bare `!=` reads both as a
    # genuine disagreement and destroys a declaration, key_tradeoff and reason
    # that already name the DETERMINISTIC winner; and the `_scoring_winner is
    # None` path below would return a non-index straight into
    # `product_names[...]`. Anything unusable collapses to the same 0 the
    # `.get(..., 0)` default already implies.
    # NB bool is deliberately left alone: it is an int subclass, so True/False
    # already compare as 1/0, which is the pre-existing behaviour.
    if isinstance(_gpt_winner, str) and _gpt_winner.strip().lstrip("+").isdigit():
        _gpt_winner = int(_gpt_winner.strip())
    elif not isinstance(_gpt_winner, int):
        _gpt_winner = 0
    # Legacy fixtures / scoring-disabled mode: GPT's index and prose both stand.
    if _scoring_winner is None:
        return _gpt_winner
    winner_index = _scoring_winner
    if _scoring_winner == _gpt_winner:
        return winner_index

    names = list(product_names or [])
    _winner_name = _name_at_index(names, winner_index)
    # Surface the disagreement so we can audit how often the GPT verdict prose
    # names a different winner than the score. Low volume (only fires on
    # mismatch); the product names make the repair gradeable from logs.
    # Field names and `_name_at_index` are kept exactly as they ship today —
    # this log is already being read, and `_name_at_index` is the defensive
    # lookup that keeps a legacy empty `product_names` (or a non-int GPT index)
    # from raising inside a diagnostic.
    logger.warning(
        "WINNER_INDEX_MISMATCH scoring=%s gpt=%s "
        "win_margin=%s scoring_name=%r gpt_name=%r "
        "— using deterministic scoring",
        _scoring_winner,
        _gpt_winner,
        (scoring_result or {}).get("win_margin", 0),
        _winner_name,
        _name_at_index(names, _gpt_winner),
    )

    # BC alias: `result["comparison"]["winner_index"]` shipped GPT's stale index.
    comparison["winner_index"] = winner_index

    if _winner_prose_reconcile_enabled():
        comparison.update(
            deterministic_verdict_fields(scoring_result, names, tradeoffs or [])
        )
        return winner_index

    if comparison.get("winner_declaration"):
        comparison["winner_declaration"] = ""
    if comparison.get("key_tradeoff"):
        comparison["key_tradeoff"] = ""
    if comparison.get("winner_reason"):
        comparison["winner_reason"] = _QUALITATIVE_WINNER_REASON(_winner_name)
    return winner_index


def scrub_verdict_prose(
    comparison: Dict[str, Any],
    product_names: List[str],
    winner_index: int,
) -> bool:
    """W4-12 / PO-VERDICT-TRUTH-03 + -09 — THE fail-closed score-internals scrub
    of every user-visible GPT verdict field, applied to `comparison` IN PLACE.

    It is the SIB-4 block (value_context / best_for / specs_comparison /
    personalized_insights) MOVED out of `build_comparison_response`, plus the
    winner-text write-back (winner_reason -> scrubbed or the qualitative
    fallback; key_tradeoff / winner_declaration only when the key is present),
    so the SSE `verdict` frame (scs, right after `reconcile_winner_prose`) and
    the builder share ONE scrub. Idempotent (`strip_score_internals` is), so the
    builder's second call on the same dict changes nothing.

    Returns True iff the INCOMING winner_reason was a non-empty string that the
    strip EMPTIED (the fallback reason is then served) AND that text is not our
    own: neither the qualitative fallback for the reconciled winner nor the
    reconcile's deterministic replacement (R8). So a partial strip, a reason the
    reconcile already replaced, and this helper's own write-back (the builder's
    second call over a frame the SSE path already scrubbed) are never counted,
    even when the winner's display name itself trips the strip (e.g.
    "5-Point Harness"). When True it logs ONE `[VERDICT_SCRUB]` WARNING (no
    query, no user id) — one line per request."""
    _vc = comparison.get("value_context")
    if isinstance(_vc, dict):
        for _k, _v in list(_vc.items()):
            if isinstance(_v, str):
                _vc[_k] = strip_score_internals(_v)
    elif isinstance(_vc, str):
        comparison["value_context"] = strip_score_internals(_vc)
    _bf = comparison.get("best_for")
    if isinstance(_bf, dict):
        for _k, _v in list(_bf.items()):
            if isinstance(_v, str):
                _bf[_k] = strip_score_internals(_v)
    _sc = comparison.get("specs_comparison")
    if isinstance(_sc, dict):
        for _k, _v in list(_sc.items()):
            if isinstance(_v, list):
                _sc[_k] = [s for s in _v if not has_score_internals(s)]
    _pi = comparison.get("personalized_insights")
    if isinstance(_pi, list):
        for _item in _pi:
            if isinstance(_item, dict) and isinstance(_item.get("insight"), str):
                _item["insight"] = strip_score_internals(_item["insight"])
    # Winner text — the builder's exact `_winner_name` / `_scrubbed_*`
    # expressions, written back (the WS-A alias rule for the optional keys).
    _winner_name = product_names[winner_index] if product_names else ""
    _original = comparison.get("winner_reason", "")
    _stripped = strip_score_internals(_original)
    comparison["winner_reason"] = _stripped or _QUALITATIVE_WINNER_REASON(_winner_name)
    if "key_tradeoff" in comparison:
        comparison["key_tradeoff"] = strip_score_internals(comparison.get("key_tradeoff", "")) or ""
    if "winner_declaration" in comparison:
        comparison["winner_declaration"] = (
            strip_score_internals(comparison.get("winner_declaration", "")) or ""
        )
    # R8 — decided from the INCOMING text only; our own fallback / the
    # reconcile's deterministic replacement is never counted (or logged).
    _own_texts = (_QUALITATIVE_WINNER_REASON(_winner_name),) + _deterministic_winner_reasons(_winner_name)
    scrubbed = (
        isinstance(_original, str) and bool(_original.strip()) and _stripped == ""
        and _original.strip() not in _own_texts
    )
    if scrubbed:
        logger.warning(
            "[VERDICT_SCRUB] winner_reason emptied by the score-internals scrub winner=%r dropped=%r",
            _winner_name, _original[:200],
        )
    return scrubbed


def _eval_capture_debug_enabled() -> bool:
    """S3 L3 v2 — EVAL_CAPTURE_DEBUG flag (default OFF). When ON, the response
    serializes the RAW per-product scoring INPUTS (fact_check) under
    overview.products[i]._debug_capture so the offline param sweep can re-run the
    v2 scorer EXACTLY (the harness re-normalizes — A1/gap-tol change normalization
    — so it needs raw inputs, not the post-norm breakdown). Flipped on Railway
    ONLY for the one full-200 capture run; OFF in normal prod (zero user-facing
    change, no payload bloat)."""
    return os.environ.get("EVAL_CAPTURE_DEBUG", "").strip().lower() in (
        "1", "true", "yes", "on",
    )


def _debug_capture_payload(pd: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Raw scoring inputs the captured body otherwise omits — currently the raw
    fact_check (the reliability dim INPUT). specs/price.source_method/rating/
    review_count/category already live in overview+specs, so fact_check is the
    one missing input for an EXACT offline re-score. None when no fact_check."""
    fc = pd.get("fact_check")
    if not isinstance(fc, dict):
        return None
    return {"fact_check": fc}


def _grounded_gpt_winner(comparison: Dict[str, Any]) -> Optional[int]:
    """Return the verdict's INDEPENDENT winner index (0/1) ONLY when it is
    grounded (model self-reported it justified the call from the supplied facts,
    not a guess) and the index is a valid 0/1 int. None otherwise (older prompt,
    parse miss, ungrounded guess, or malformed index) so the caller falls back
    to the deterministic winner. The `grounded` gate is the no-estimation
    guardrail — an admitted guess never overrides."""
    if not isinstance(comparison, dict):
        return None
    if comparison.get("independent_winner_grounded") is not True:
        return None
    idx = comparison.get("independent_winner_index")
    # Reject bools (bool is an int subclass) and non-0/1 values.
    if isinstance(idx, bool) or not isinstance(idx, int):
        return None
    if idx not in (0, 1):
        return None
    return idx


def derive_rating_from_scores(overall_score: float) -> float:
    """Derive a synthetic rating (1-5 scale) from overall score when no real rating exists."""
    rating = 2.5 + (overall_score / 100) * 2.3
    return round(min(rating, 4.8), 1)


# Bundle C v1 hot-fix wrappers — wire the A.4.5 + A.9.1 helpers from
# scoring_service + structured_comparison_service into the response so
# they actually surface in production payloads. Both are defensive — any
# import / runtime error falls back to a safe default (None for
# comparison_quality so frontend gets the legacy null contract; [] for
# applied_shifts per spec § 7a chip-hides-when-empty rule).


def _safe_detect_comparison_quality(product_data: List[Dict[str, Any]]):
    try:
        from app.services.structured_comparison_service import detect_comparison_quality
        return detect_comparison_quality(product_data, post_fallback=True)
    except Exception:  # noqa: BLE001 — never let a hot-fix wrapper crash the response
        return None


# Bundle D Task 2.B.5 (A.6.4 + A.6.5) — per-product value_match + bundle-
# level budget_mismatch metadata. value_match indicates whether a product's
# price tier matches the user's stated budget preference; budget_mismatch
# flips True when the WINNER product's tier disagrees with the user's
# budget. Both are pure-derivation helpers (no API calls, no side effects)
# so they can be computed unconditionally from existing scoring_result
# data + user_preferences.budget.

# Tier alignment matrix — exact match scores 'match', adjacent tiers score
# 'near', everything else scores 'mismatch'. The 5-tier ordering follows
# Migration 024: budget < mid < premium < luxury < top_tier.
_PRICE_TIER_ORDER = ["budget", "mid", "premium", "luxury", "top_tier"]


def _compute_value_match(product_tier: str, budget_pref: Optional[str]) -> str:
    """Bundle D A.6.4 — classify a product's value-vs-budget alignment.

    Returns 'match' (exact tier hit), 'near' (one tier off either way),
    'mismatch' (two+ tiers off), or 'unknown' (no budget preference, or
    unrecognized tier).

    Used by FE to render a per-product budget-fit indicator next to the
    price chip on the overview card.
    """
    if not budget_pref or budget_pref not in _PRICE_TIER_ORDER:
        return "unknown"
    if not product_tier or product_tier not in _PRICE_TIER_ORDER:
        return "unknown"
    pref_idx = _PRICE_TIER_ORDER.index(budget_pref)
    product_idx = _PRICE_TIER_ORDER.index(product_tier)
    gap = abs(pref_idx - product_idx)
    if gap == 0:
        return "match"
    if gap == 1:
        return "near"
    return "mismatch"


def _compute_budget_mismatch(
    winner_tier: Optional[str],
    budget_pref: Optional[str],
) -> bool:
    """Bundle D A.6.5 — flag at metadata level when the chosen winner's
    price tier doesn't align with the user's stated budget preference.

    True iff the winner's tier is two or more tiers off from the user's
    budget (i.e. _compute_value_match returns 'mismatch'). False when:
      - user has no budget set ('unknown')
      - winner tier is unknown
      - winner is in-tier or one tier off

    FE uses this to decide whether to render a 'this might stretch your
    budget' caption beside the verdict.
    """
    return _compute_value_match(winner_tier, budget_pref) == "mismatch"


def _compose_variant_string(product: Dict[str, Any], category: str) -> str:
    """Lane 1 L1.7 — build a short variant tag like '128GB · Black' for
    the product card. Category-aware: phones get storage+color+ram,
    fragrances get volume+concentration, supplements get dose+form,
    fashion gets size+color+material, etc.

    Returns "" when no hooks fire so the FE renders the title alone.
    Caps at 3 segments to fit narrow phones (design Screen 1 contract).
    """
    if not isinstance(product, dict):
        return ""
    specs = product.get("specs") or {}
    if not isinstance(specs, dict):
        return ""

    # Category-specific extraction order. The first 3 hits become the
    # rendered tag; everything past the cap is dropped.
    if category == "electronics":
        keys = ("storage", "color", "ram")
    elif category == "fragrances":
        keys = ("volume_ml", "concentration")
    elif category == "fashion":
        keys = ("size", "color", "material")
    elif category in ("supplements", "vitamins"):
        keys = ("active_ingredient", "form", "serving_size")
    elif category in ("makeup",):
        keys = ("shade", "finish", "spf")
    elif category in ("skincare",):
        keys = ("volume_ml", "form", "spf")
    elif category in ("haircare",):
        keys = ("volume_ml", "hair_type", "form")
    elif category in ("grocery",):
        keys = ("weight", "package_size", "flavor")
    else:
        # `other` / unknown — grab a few common hooks generically.
        keys = ("size", "color", "volume_ml", "weight")

    parts: list[str] = []
    for key in keys:
        if len(parts) >= 3:
            break
        value = specs.get(key)
        if value in (None, "", []):
            continue
        # A6 — a literal "no data" token ("N/A"/"unknown"/"-"/"none") must NOT
        # leak into the variant tag (would render "N/A · N/A"). Skip any string
        # value whose lowercased/stripped form is a known NA token.
        if isinstance(value, str) and value.strip().lower() in _SPEC_NA_TOKENS:
            continue
        # Tidy ml-style numerics.
        if key == "volume_ml":
            try:
                parts.append(f"{int(float(value))}ml")
            except (TypeError, ValueError):
                parts.append(str(value).strip())
        else:
            parts.append(str(value).strip())
    return " · ".join(parts[:3])


# Fields where SMALLER values win the comparison (e.g. weight — lighter
# phone is better). Defaults to LARGER-wins for everything else.
_SPEC_SMALLER_WINS = {
    "weight",
    "weight_g",
    "weight_grams",
    "thickness",
    "thickness_mm",
    "depth",
    "size",  # ambiguous; better to leave to string-equality
}

# Spec fields with internal-only / metadata semantics — never emit as
# comparable rows on Screen 4.
_SPEC_INTERNAL_FIELDS = {
    "_field_confidence",
    "_internal",
    "_extraction_metadata",
}

# Tokens that signal "no data" on a string spec — the populated side
# wins the comparison.
_SPEC_NA_TOKENS = {"n/a", "na", "none", "unknown", "-", ""}

# INC-RT1 B-c (ENABLE_SPEC_SIZE_NO_WINNER, default OFF, read per call as the FIRST
# statement of _spec_row_winner): a bottle, pack or serving count is a fact of the
# listing, never a win, so a row of one of these fields carries no winner (a one-sided
# N/A included). weight, weight_g, dimensions and serving_size keep today's rule.
_SPEC_SIZE_FIELDS = frozenset({
    "volume", "size", "count", "size_options", "volume_ml", "vol_ml", "vol_g",
    "container_size", "servings", "bags_count", "size_ml",
})


def spec_size_no_winner_enabled() -> bool:
    """INC-RT1 S3: ENABLE_SPEC_SIZE_NO_WINNER, read per call (the house idiom)."""
    return os.getenv("ENABLE_SPEC_SIZE_NO_WINNER", "false").strip().lower() in ("true", "1", "yes", "on")


import re as _re_specs


# Task C3 — price-adjective phrases that must NOT appear in a pro/con when the
# product's price is pending (unavailable). They would render beside a "Pricing
# lands in a future update" card and read as a contradiction. Defense-in-depth
# beside the verdict-safe price projection (C1) and the prompt clause (C2).
_PRICE_ADJECTIVE_RE = _re_specs.compile(
    r"premium\s+price|affordabl|cheap(?:er|est)?\b|expensiv|"
    r"great\s+value|over[\s-]?priced|value\s+for\s+money|good\s+value|"
    r"well\s+priced|budget[\s-]?friendly|pric(?:e|ey|ier|y)\b",
    _re_specs.I,
)


def _leaks_price_adjective(text) -> bool:
    """True if a pro/con string asserts a price adjective (premium price,
    affordable, cheaper, great value, ...). Used to fail-closed drop such
    strings for a product whose price is pending."""
    return bool(text) and isinstance(text, str) and bool(_PRICE_ADJECTIVE_RE.search(text))


# --------------------------------------------------------------------------- INC-RT1
# RESULT-TRUTH (ENABLE_RESULT_TEXT_TRUTH, default OFF; read ONCE per build by
# build_comparison_response right after the C3 drop, the first statement of the path:
# OFF nothing below runs and the body is byte-identical). ON, three rules over the
# model's result text, PLANNED ON COPIES (_rt_plan) and written at once (_rt_apply) only
# after the scoring pass and its step 6 (_rt_scoring_step) succeeded; any fault ships the
# flag-OFF body with ONE WARNING naming the exception type only.
#   B-a  a side whose price is not shown (the INC-P2 wire view when present): with both
#        names, full names, dedup forms and brands masked, the price-claim pattern drops
#        a matching pair-level unit and a matching unit of that side, and that side's
#        value_context ships empty; a priced side's own unit drops only when it matches
#        AND names the unpriced side by a distinctive word.
#   T3   a side with no shown price, no picture the app would load and no real rating or
#        review count: its own fields and every pair-level text ship empty (the reason
#        falls back to the qualitative sentence), the other side's units naming it are
#        dropped (FIX1: by a distinctive word that is no common English word, or by a whole
#        name form), and step 6 marks every non-core dim limited_data with no winner, ranks
#        no dim in the factual verdict (line2 empty when it is the runner-up) and empties
#        winner_evidence.
#   W2   fragrances only and DROP-ONLY (a unit is dropped whole, never rewritten): a unit
#        stating a bottle size other than the priced size of a shown side is dropped.
# Units: a list item is one unit; a string splits into sentences and its survivors are
# joined by one space; a non-text unit is kept as is. The patterns are module globals,
# read at call time and called only through .search.
def result_text_truth_enabled() -> bool:
    """INC-RT1 S1: ENABLE_RESULT_TEXT_TRUTH, read once per build (the house idiom)."""
    return os.getenv("ENABLE_RESULT_TEXT_TRUTH", "false").strip().lower() in ("true", "1", "yes", "on")


# B-a: the C3 pattern's own text (read from its object, so C3's rows keep guarding that
# part) widened by price-shaped phrases and currency amount shapes. English only.
# FIX1: "at all costs", "the learning curve is steep" and a time investment are no claims;
# the Gulf short codes KD, QR, SR, Dh and Dhs and the riyal, rial, dirham, dollar and euro
# words count ONLY beside an amount (either order; never "QR code", "SR-71" or "SR44"); a
# few more price idioms (bang for buck, for the same money, kinder on the wallet, half the
# cost, a better buy, worth every penny, ...).
_RT_PRICE_CLAIM_RE = _re_specs.compile(
    "(?:" + _PRICE_ADJECTIVE_RE.pattern + ")" + (
        r"|\b(?:better|best|greater|superior|stronger|solid|excellent|strong|exceptional|outstanding"
        r"|unbeatable|top|smart|smarter|more|less|higher|lower)\s+value\b"
        r"|(?<!nutritional\s)(?<!nutrition\s)(?<!energy\s)(?<!caloric\s)(?<!calorific\s)"
        r"\bvalue[\s-]+(?:per|pick|proposition|play|option|choice|buy)\b"
        r"|\bvalue[\s-]+for[\s-]+(?:the\s+|your\s+)?money\b|\bon\s+value\b"
        r"|(?<!\ball\s)\bcosts\b|\bcostlier\b|\bcost[\s-]?effective\b"
        r"|\b(?:lower|higher|less|more|extra|added|low|high)[\s-]+cost\b"
        r"|\bfraction\s+of\s+the\s+cost\b|\bcost[\s-]+per[\s-]+\w+"
        r"|\bpriced\b|\bpricing\b|\bprice[\s-]?tag\b|\boutlay\b|\bresale\b|\bmsrp\b|\brrp\b"
        r"|\bretails?\s+(?:for|at|around|about|under|below)\b|\bfull\s+retail\b"
        r"|\b(?:below|under|off)\s+(?:list|retail|rrp|msrp)\b"
        r"|\b(?:for|of|your|the|extra|less|more)\s+money\b"
        r"|\bmoney[\s-]+(?:saver|saving|well\s+spent)\b"
        r"|\bpa(?:y|ys|id)\s+(?:extra|more|less|double|twice|a\s+premium|for)\b|\bpaying\b"
        r"|\bsaves?\s+(?:you\s+)?(?:money|(?:around|about|up\s+to|nearly|over|roughly)\s+)?"
        r"(?:money|bhd|bd|usd|\$|dinars?|fils|\d+(?:[.,]\d+)?\s*(?:bhd|bd|usd|dinars?|fils)\b)"
        r"|\bsavings?\s+of\s+(?:about\s+|around\s+|up\s+to\s+|nearly\s+)?"
        r"(?:bhd|bd|\$|\d+(?:[.,]\d+)?\s*(?:bhd|bd|dinars?|fils|usd))"
        r"|\b(?:easy|easier|light|lighter|gentle|gentler|hard|harder|heavy|heavier|kind|kinder)"
        r"\s+(?:on|to)\s+(?:the|your)\s+(?:wallet|pocket|budget)\b"
        r"|\bwallet[\s-]+friendly\b"
        r"|\bon\s+a\s+(?:tight\s+|limited\s+|strict\s+)?budget\b"
        r"|\bbudget[\s-]+(?:option|pick|alternative|buy|choice|conscious|price|tier)\b"
        r"|\bbreak\s+the\s+bank\b|\bbang[\s-]+for[\s-]+(?:the\s+|your\s+)?buck\b"
        r"|\b(?:good|great|better|best)\s+deal\b(?!\s+(?:of|more|less|[a-z]+er)\b)"
        r"|\bbargain\b|\bpocket[\s-]?friendly\b|\bdiscount(?:s|ed)?\b|\bon\s+sale\b"
        r"|\b(?:often|usually|frequently|regularly|currently|sometimes|commonly)"
        r"\s+on\s+(?:offer|promotion)\b"
        r"|\bpromotions?\b|\bsplurge\b|(?<!time\s)\binvestment\b(?!\s+of\s+(?:time|effort))"
        r"|\ba\s+steal\b"
        r"|\bfor\s+less\b(?!\s+than\s+(?:\d|an?\b|one\b))"
        r"|\beconomical\b|\bdearer\b|\bsmarter\s+buy\b|\bentry[\s-]+level\b"
        r"|\bpremium\s+(?:over|for)\b|\bcommands?\s+a\s+premium\b"
        r"|\bundercuts?\b|\bthrifty\b|\bmarked\s+down\b|\bmarkdowns?\b"
        r"|\bsells?\s+for\s+(?:more|less|about|around|under|over|roughly|nearly|\d)"
        r"|\b(?:multi[\s-]?pack|bundle|bulk|promo|promotional|special|seasonal)"
        r"\s+(?:deals?|offers?|pricing|prices?)\b"
        r"|\basks?\s+(?:a\s+lot|too\s+much)\b|\basking\s+price\b"
        r"|\b(?:flagship|premium|mid[\s-]?range|mid[\s-]?tier|budget|designer|luxury|niche)"
        r"[\s-]+(?:money|cost|prices|pricing)\b"
        r"|\b(?:effective|upfront|running|total|initial)\s+(?:cost|spend)\b|\bcost\s+of\s+ownership\b"
        r"|\b(?:smart|smarter|sensible|wise|wiser)\s+(?:buy|purchase|spend)\b|\bwallet[\s-]+kind\b"
        r"|\bsteep\s+for\b|(?<!curve\s)\b(?:is|are|looks|feels|seems)\s+steep\b"
        r"|\bsteep(?:ly)?[\s-]+priced\b"
        r"|\bspend(?:ing)?\s+(?:less|more)\b"
        r"(?!\s+(?:time|hours?|minutes?|days?|nights?|effort|energy|evenings?|mornings?))"
        r"|\b(?:extra|lower|higher|sensible|small|smaller|bigger|big)\s+spend\b|\bfor\s+the\s+spend\b"
        r"|\bdinars?\b|\bfils\b"
        r"|\b(?:bhd|bd|aed|qar|kwd|omr|usd)\s?\d|\bsar\s?\d(?![\d.,]*\s*w/kg)"
        r"|\d(?:[.,]\d+)?\s?(?:bhd|bd|aed|sar|qar|kwd|omr|usd)\b|\$\s?\d"
        r"|\bprices\b|\bpriciest\b|\bafford\b|\bcostly\b"
        r"|\bcost\s+(?:you|less|more|twice|double|half|about|around|nearly|over|under|\d)"
        # FIX1 (M-B): a Gulf short code or a currency word beside an amount, either order
        r"|\b(?:kd|qr|sr|dhs?)(?:\.\s*|\s+)\d+(?:[.,]\d+)?(?!\w)"
        r"|\d(?:[.,]\d+)?\s?(?:kd|qr|sr|dhs?)\b(?!-)(?!\s*codes?\b)"
        r"|\d(?:[.,]\d+)?\s*(?:riyals?|rials?|dirhams?|dollars|euros)\b"
        r"|\b(?:riyals|rials|dirhams|dollars|euros)\s*\d"
        # FIX1 (MINOR-2): price idioms that matched no known non-claim
        r"|\bfor\s+the\s+same\s+(?:money|spend|outlay|cash)\b"
        r"|\bfor\s+(?:much|far|considerably|significantly|substantially|a\s+lot|way)\s+less\b"
        r"(?!\s+(?:time|hours?|minutes?|days?|effort|energy|than\s+(?:\d|an?\b|one\b)))"
        r"|\b(?:sells?|retails?)\s+(?:for\s+)?(?:well|far|much|considerably|significantly)"
        r"\s+(?:less|under|below)\b"
        r"|\b(?:half|twice|double|triple|a\s+(?:third|quarter|fifth)\s+of)\s+the\s+(?:cost|spend|money)\b"
        r"|(?<!\bat\s)\b(?:better|best|great|good)\s+buy\b(?!-)"
        r"|\bsticker\s+shock\b|\b(?:above|below|under|lower|steep|high|hefty)\s+sticker\b"
        r"|\b(?:low|lower|accessible|affordable|friendlier)\s+entry[\s-]+point\b|\bluxury\s+purchase\b"
        r"|\boverspend(?:ing)?\b|\bhousehold\s+budget\b|\bbuy[\s-]+one[\s-]+get[\s-]+one\b"
        r"|\bcharges?\s+(?:extra\s+for|a\s+(?:hefty\s+)?(?:brand\s+)?premium)\b|\bextra\s+cash\b"
        r"|\basks?\s+(?:nearly|almost|about|around|roughly)\s+(?:twice|double|triple|\w+\s+times)\b"
        r"|\basks?\s+(?:more|less)\s+for\b"
        r"|\bthrift(?:ier|iest)\b|\bbudget[\s-]?friendl(?:ier|iest)\b|\bworth\s+every\s+(?:penny|cent)\b"
    ),
    _re_specs.I,
)
# Sentence units: the text_sanitize rule with no break after fl. / oz. / vs. / no. / st. /
# approx., so "1.7 fl. oz." stays inside one unit.
_RT_SENT_SPLIT = _re_specs.compile(
    r"(?<=[.!?])(?<!\bfl\.)(?<!\boz\.)(?<!\bvs\.)(?<!\bno\.)(?<!\bst\.)(?<!\bapprox\.)\s+",
    _re_specs.I,
)
# W2 bottle-size tokens: a number ("d,ddd" thousands, a decimal point, or a decimal comma
# with one or two digits) then ml / millilitre(s) / fl oz / oz / ounce(s). FIX1: the separator
# (spaces, an optional dash, spaces) is written so a run of spaces has one reading.
_RT_SIZE_RE = _re_specs.compile(
    r"(?<![\d.,])(\d{1,3}(?:,\d{3})+|\d{1,4}(?:\.\d+)?|\d{1,4},\d{1,2}(?!\d))\s*(?:-\s*)?"
    r"(ml|mls|millilit(?:er|re)s?|fl\.?\s*oz\.?|oz\.?|ounces?)(?![a-z])",
    _re_specs.I,
)
# A size token followed by per / a day / daily / each day states no bottle size.
_RT_SIZE_AFTER_RE = _re_specs.compile(r"^\s*(?:per\b|a\s+day\b|daily\b|each\s+day\b)", _re_specs.I)
_RT_OZ_ML = 29.5735
_RT_SIZE_TOLERANCE = 0.03
_RT_INF = float("inf")
# T3 name rule: the grammar and concentration words, and the generic note, colour and
# edition words, are never a distinctive name token.
_RT_NAME_STOP = frozenset({
    "edp", "edt", "edc", "eau", "de", "parfum", "perfume", "toilette", "cologne", "for",
    "men", "women", "man", "woman", "him", "her", "unisex", "the", "and", "intense",
    "extrait", "spray", "pour", "homme", "femme", "new", "with", "of",
})
_RT_NAME_DESCRIPTORS = frozenset({
    "absolu", "absolute", "amber", "aqua", "attar", "black", "blue", "body", "citrus",
    "classic", "collection", "dark", "dream", "edition", "elixir", "extreme", "floral",
    "fresh", "gift", "gold", "golden", "king", "leather", "light", "limited", "mist",
    "mood", "musk", "night", "nights", "noir", "ocean", "oil", "original", "oud", "pink",
    "pure", "queen", "red", "rose", "royal", "saffron", "sea", "set", "silver", "sky",
    "spicy", "sport", "sun", "sweet", "tobacco", "vanilla", "white", "wood", "woods", "woody",
})
# FIX1 (M-A): more note, colour, material and edition words, never a distinctive token.
_RT_NAME_NOTES = frozenset({
    "acqua", "agarwood", "almond", "ambergris", "ambrette", "ambroxan", "anise", "apple", "apricot",
    "argento", "azure", "basil", "beige", "benzoin", "bergamot", "berries", "berry", "bianco", "birch",
    "blackberry", "blackcurrant", "blanc", "bleu", "blossom", "blush", "boise", "bronze", "brown",
    "cacao", "cafe", "caramel", "cardamom", "cashmere", "cassis", "cedar", "cedarwood", "cedrat",
    "chamomile", "cherry", "chestnut", "choco", "chocolate", "cinnamon", "citron", "clove", "cobalt",
    "cocoa", "coconut", "coffee", "cognac", "copper", "coral", "coriander", "cotton", "cream",
    "creamy", "crimson", "crystal", "cuir", "cumin", "cypress", "denim", "diamond", "ebony", "elemi",
    "emerald", "essence", "exclusive", "fig", "fir", "frangipani", "frankincense", "freesia", "fruity",
    "galbanum", "gardenia", "geranium", "ginger", "grape", "grapefruit", "green", "grey", "gray",
    "guaiac", "hazelnut", "heliotrope", "honey", "honeysuckle", "incense", "indigo", "iris", "ivory",
    "jade", "jasmine", "juniper", "labdanum", "lavender", "lemon", "lilac", "lily", "lime", "linen",
    "lotus", "lychee", "magnolia", "mandarin", "mango", "marine", "melon", "mimosa", "mint", "moss",
    "myrrh", "narcissus", "navy", "neroli", "nero", "nutmeg", "oakmoss", "olibanum", "olive", "onyx",
    "orange", "orchid", "oro", "orris", "osmanthus", "patchouli", "peach", "pear", "pearl", "peony",
    "pepper", "pine", "pineapple", "pistachio", "platinum", "plum", "pomegranate", "powder",
    "powdery", "praline", "prive", "privee", "purple", "raspberry", "resin", "rhubarb", "rosemary",
    "rosso", "rouge", "ruby", "rum", "sage", "salt", "sandalwood", "santal", "sapphire", "satin",
    "scarlet", "signature", "silk", "smoke", "smoky", "spice", "spices", "strawberry", "styrax",
    "suede", "sugar", "tangerine", "tea", "teal", "thyme", "tonka", "tuberose", "turquoise", "vanille",
    "velvet", "verde", "vetiver", "violet", "whisky", "wine", "yellow", "ylang", "yuzu",
})
# FIX1 (M-A): common English words. A side's distinctive token that is one of these names
# that side only when the unit also holds one of its name forms as a whole phrase
# (_rt_name_phrases): "Good Girl", "Stronger With You", "The One" and "Legend" no longer
# make an item that says "good", "you", "one" or "legend" about its own side name them.
_RT_NAME_COMMON = frozenset({
    "about", "above", "across", "after", "again", "against", "air", "all", "almost", "alone",
    "along", "already", "also", "always", "among", "angel", "another", "any", "anyone", "anything",
    "are", "around", "art", "ask", "away", "baby", "back", "bad", "base", "beautiful", "beauty",
    "because", "been", "before", "behind", "being", "believe", "below", "best", "better", "between",
    "beyond", "big", "bit", "bliss", "bloom", "bold", "born", "boss", "both", "bottle", "bottled",
    "boy", "boys", "bright", "brighter", "brother", "but", "buy", "call", "came", "can", "care",
    "case", "chance", "change", "charm", "city", "class", "clean", "clear", "close", "cloud", "club",
    "code", "cold", "come", "comes", "cool", "could", "couldn", "country", "cut", "daily", "dare",
    "day", "days", "dear", "deep", "did", "didn", "different", "does", "doesn", "doing", "don",
    "done", "door", "down", "during", "each", "early", "easy", "either", "else", "end", "energy",
    "enough", "eternity", "even", "ever", "every", "eye", "eyes", "face", "fact", "fall", "family",
    "fantasy", "far", "fast", "father", "feel", "feeling", "feels", "felt", "few", "fine", "fire",
    "first", "five", "flower", "flowers", "force", "form", "found", "four", "free", "friend",
    "friends", "from", "full", "fun", "game", "gave", "gentle", "gentleman", "get", "gets", "girl",
    "girls", "give", "given", "gives", "glory", "goes", "going", "gone", "good", "got", "great",
    "greatness", "group", "guilty", "guy", "had", "hadn", "half", "hand", "happy", "hard", "has",
    "hasn", "have", "haven", "having", "head", "hear", "heart", "heat", "heavy", "held", "help",
    "here", "hero", "high", "his", "hold", "home", "hope", "hot", "hour", "hours", "house", "how",
    "human", "ice", "idea", "inside", "into", "isn", "its", "joy", "just", "keep", "kept", "kind",
    "kiss", "knew", "know", "known", "lady", "land", "large", "last", "late", "later", "lead",
    "least", "leave", "left", "legend", "less", "let", "life", "like", "line", "little", "live",
    "lives", "long", "look", "looks", "lost", "lot", "lots", "love", "loved", "lover", "lovers",
    "lucky", "made", "magic", "main", "make", "makes", "male", "many", "may", "maybe", "mean",
    "might", "million", "mind", "mine", "miss", "mister", "moment", "money", "moon", "more",
    "morning", "most", "mother", "move", "much", "must", "myself", "name", "near", "need", "needs",
    "never", "next", "nice", "nine", "none", "nor", "not", "nothing", "now", "number", "off",
    "often", "old", "once", "one", "ones", "only", "onto", "open", "other", "others", "our", "out",
    "over", "own", "paradise", "part", "party", "past", "people", "perfect", "person", "place",
    "play", "point", "power", "pretty", "prince", "princess", "private", "put", "quite", "rain",
    "rare", "rather", "ready", "real", "really", "reason", "rest", "rich", "right", "road", "room",
    "run", "said", "same", "saw", "say", "says", "second", "secret", "see", "seem", "seen", "sense",
    "seven", "several", "sexy", "shall", "share", "she", "short", "should", "shouldn", "show",
    "side", "simple", "since", "six", "small", "smile", "smooth", "soft", "some", "someone",
    "something", "soon", "soul", "special", "spirit", "star", "stars", "start", "still", "stop",
    "story", "strong", "stronger", "strongest", "such", "summer", "sure", "take", "taken", "takes",
    "talk", "ten", "than", "that", "their", "them", "then", "there", "these", "they", "thing",
    "things", "think", "third", "this", "those", "though", "thought", "three", "through", "time",
    "times", "today", "together", "told", "too", "took", "top", "touch", "toward", "true", "truth",
    "try", "turn", "twelve", "twenty", "two", "under", "until", "upon", "use", "used", "very",
    "view", "voice", "walk", "want", "wanted", "wants", "warm", "was", "wasn", "watch", "water",
    "way", "ways", "well", "went", "were", "weren", "what", "when", "where", "whether", "which",
    "while", "who", "whole", "whom", "whose", "why", "wild", "will", "win", "winter", "wish",
    "within", "without", "won", "wonder", "word", "work", "works", "world", "would", "wouldn",
    "yes", "yet", "you", "young", "your", "yours", "yourself",
})
# Runs of [0-9a-z] and Arabic letters (the Arabic block is built with chr(): ASCII source).
_RT_NAME_WORD_RE = _re_specs.compile("[0-9a-z" + chr(0x0600) + "-" + chr(0x06FF) + "]+")


def _rt_shown(view: Any) -> bool:
    """A shown price: a dict, not pended, a finite amount above 0 (bool excluded)."""
    if not isinstance(view, dict) or view.get("unavailable") is True:
        return False
    amount = view.get("amount")
    return (isinstance(amount, (int, float)) and not isinstance(amount, bool)
            and amount > 0 and amount != _RT_INF)


def _rt_usable_image(url: Any) -> bool:
    """A picture the app would load: the client's own test, a non-empty string after trim."""
    return isinstance(url, str) and bool(url.strip())


def _rt_real_review(pd: Dict[str, Any]) -> bool:
    """A real rating (a number, bool excluded, not derived) or a real review count above 0."""
    rating, count = pd.get("rating"), pd.get("review_count")
    real_rating = (isinstance(rating, (int, float)) and not isinstance(rating, bool)
                   and pd.get("rating_derived") is not True)
    return real_rating or (isinstance(count, int) and not isinstance(count, bool) and count > 0)


# _rt_fold folds at most this many characters of one text: the first ones
# (the number of category_gate.MAX_TEXT_CHARS).
_RT_FOLD_MAX_CHARS = 4096


def _rt_fold(text: Any) -> str:
    """NFKD with the combining marks dropped, then casefold (a non-text value reads "")."""
    decomposed = unicodedata.normalize("NFKD", text[:_RT_FOLD_MAX_CHARS] if isinstance(text, str) else "")
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def _rt_words(text: Any) -> set:
    """The folded word runs of a text."""
    return set(_RT_NAME_WORD_RE.findall(_rt_fold(text)))


def _rt_name_tokens(pd: Dict[str, Any]) -> set:
    """A side's name tokens from brand, name and full_name: runs of 3 or more with no
    digit, minus the stop and descriptor words (FIX1: and the note, colour and edition words)."""
    text = " ".join(v for v in (pd.get("brand"), pd.get("name"), pd.get("full_name")) if isinstance(v, str))
    return {t for t in _rt_words(text)
            if len(t) >= 3 and t not in _RT_NAME_STOP and t not in _RT_NAME_DESCRIPTORS
            and t not in _RT_NAME_NOTES and not any(c.isdigit() for c in t)}


def _rt_name_phrases(pd: Dict[str, Any], distinct: set) -> List[Any]:
    """FIX1 (M-A): a side's name forms as whole phrases over a folded text: name, full_name,
    the dedup form, the brand and the name without a leading brand. A form counts only when
    it holds a distinctive token of the side that is no common word, or two distinctive
    tokens ("Good Girl"): a brand both sides share and a one-word common name ("Code") never
    count. A form joined to a hyphenated word ("the one-step") is not that form."""
    brand, name, full_name = (pd.get(k) if isinstance(pd.get(k), str) else ""
                              for k in ("brand", "name", "full_name"))
    folded_brand, folded_name = " ".join(_rt_fold(brand).split()), " ".join(_rt_fold(name).split())
    line = ""
    if folded_brand and folded_name.startswith(folded_brand + " "):
        line = folded_name[len(folded_brand):]
    forms = set()
    for form in (name, full_name, dedup_brand_name(brand, name), brand, line):
        words = tuple(_rt_fold(form).split())
        held = distinct & _rt_words(" ".join(words))
        if len(held) >= 2 or held - _RT_NAME_COMMON:
            forms.add(words)
    return [_re_specs.compile(r"(?<![\w-])" + r"\s+".join(_re_specs.escape(w) for w in words) + r"(?![\w-])")
            for words in sorted(forms)]


def _rt_mask_forms(product_data: List[Dict[str, Any]]) -> List[Any]:
    """The masking patterns of both sides: name, full_name, the dedup form and the
    non-empty brand; longest first, case-insensitive, whole phrase."""
    forms = set()
    for pd in product_data:
        brand, name, full_name = (pd.get(k) if isinstance(pd.get(k), str) else ""
                                  for k in ("brand", "name", "full_name"))
        for form in (name, full_name, dedup_brand_name(brand, name), brand):
            if form.strip():
                forms.add(form.strip())
    return [_re_specs.compile(r"(?<!\w)" + _re_specs.escape(form) + r"(?!\w)", _re_specs.I)
            for form in sorted(forms, key=lambda form: (-len(form), form))]


def _rt_mask(text: str, masks: List[Any]) -> str:
    """The text with every masking form replaced by a space."""
    for mask in masks:
        text = mask.sub(" ", text)
    return text


def _rt_units(text: str) -> List[str]:
    """A string's sentence units (_RT_SENT_SPLIT through .search; empty units dropped)."""
    units, start, pos = [], 0, 0
    while True:
        match = _RT_SENT_SPLIT.search(text, pos)
        if match is None:
            break
        units.append(text[start:match.start()])
        start = pos = match.end()
    units.append(text[start:])
    return [unit for unit in units if unit]


def _rt_sizes(text: str) -> List[float]:
    """W2: the bottle sizes a text states, in ml (oz and fl oz x 29.5735, to 0.1 ml); a
    token followed by per / a day / daily / each day is no bottle size."""
    sizes, pos = [], 0
    while True:
        match = _RT_SIZE_RE.search(text, pos)
        if match is None:
            break
        pos = match.end()
        if _RT_SIZE_AFTER_RE.search(text[pos:]):
            continue
        raw = match.group(1)
        parts = raw.split(",")
        if len(parts) > 1 and all(len(part) == 3 for part in parts[1:]):
            number = float("".join(parts))  # "1,000": a thousands separator
        else:
            number = float(raw.replace(",", "."))  # "1,5": a decimal comma
        unit = match.group(2).lower()
        sizes.append(round(number * _RT_OZ_ML, 1) if ("oz" in unit or "ounce" in unit) else number)
    return sizes


def _rt_same_size(size: float, priced: float) -> bool:
    """W2: two sizes are the same within 3 percent of the priced size."""
    return abs(size - priced) <= _RT_SIZE_TOLERANCE * priced


def _rt_priced_size_ml(source: Any, view: Any) -> Optional[int]:
    """W2: the priced bottle size of a shown side: the source price's own size_ml, then
    the shown view's (the INC-P2 stamp), then the listing's own size (title, then
    price['size']); an int of 1..9999 only (bool excluded); None when unknown."""
    for price in (source, view):
        size = price.get("size_ml") if isinstance(price, dict) else None
        if isinstance(size, int) and not isinstance(size, bool) and 1 <= size <= 9999:
            return size
    from app.services import price_service as _ps
    return _ps.listing_size_ml(source)


# --------------------------------------------------------------------------- INC-SZ1
# PRICED SIZE (ENABLE_PRICED_SIZE_TRUTH, default OFF, read per call as the FIRST statement of
# the pass at the end of build_comparison_response): a SHOWN fragrance price carries its own
# bottle size (price.size_ml, INC-RT1 spec 2.3.1 a, read by INC-RT1's own reader so that the
# VOLUME value and the W2 text rule never disagree), and every wire copy of a side's VOLUME
# value reads that size when the extracted value names another size or several sizes. New
# dicts and lists only: product_data is never written. An unknown priced size, no shown price,
# a pending price or another category: today's body.
_SZ_VOLUME_KEY = "volume"


def _sz_volume(value: Any, priced: int) -> Optional[str]:
    """The side's new VOLUME text, or None to keep today's: "P ml" when the extracted value
    names a bottle size other than the priced one (or several sizes); None when every size it
    names is the priced one within 3 percent (3.4 oz is 100.5 ml), when it names none, or when
    it is not text."""
    if not isinstance(value, str):
        return None
    sizes = _rt_sizes(value)
    if not sizes or all(_rt_same_size(size, priced) for size in sizes):
        return None
    return "%d ml" % priced


def _sz_plan(product_data: Any, wire: Optional[List[Any]], category_used: str) -> Dict[int, Dict[str, Any]]:
    """INC-SZ1: {side index: {"size": the priced size, "specs": a corrected specs copy or None}}
    for each SHOWN fragrance side whose priced size is known. The source and the view are
    INC-RT1's (the restored INC-P2 stash when the wire shows it). Reads only."""
    from app.services import price_service as _ps
    plan: Dict[int, Dict[str, Any]] = {}
    if not (_ps._p2_is_fragrance(category_used) and isinstance(product_data, list)):
        return plan
    for i, pd in enumerate(product_data):
        if not isinstance(pd, dict):
            continue
        view = wire[i][0] if wire else pd.get("price")
        if not _rt_shown(view):
            continue
        stash = pd.get("_p2_shown_price")
        restored = bool(wire) and wire[i][3] == "both_shown" and isinstance(stash, dict)
        size = _rt_priced_size_ml(stash if restored else pd.get("price"), view)
        if size is None:
            continue
        specs = pd.get("specs")
        volume = _sz_volume(specs.get(_SZ_VOLUME_KEY), size) if isinstance(specs, dict) else None
        plan[i] = {"size": size, "specs": dict(specs, **{_SZ_VOLUME_KEY: volume}) if volume else None}
    return plan


def _sz_writes(result: Dict[str, Any], plan: Dict[int, Dict[str, Any]], product_data: Any,
               category_used: str) -> List[Any]:
    """INC-SZ1: every (container, key, value) write of the pass, all computed first so that the
    caller's loop of plain assignments cannot stop half-way. Each value is NEW: the shown
    overview and legacy-alias prices with size_ml (only where none is carried; per_ml is not
    added), the side's specs copy on specs.products, the rebuilt specs_comparison.rows, and the
    legacy `products` alias as a new list whose changed entries are shallow copies (their
    category_profile rebuilt from the copy)."""
    from app.services import price_service as _ps
    writes: List[Any] = []
    if not plan:
        return writes

    def sized(price: Any, size: int) -> Optional[Dict[str, Any]]:
        if isinstance(price, dict) and _ps._sz_valid_size_ml(price.get("size_ml")) is None:
            return dict(price, size_ml=size)
        return None

    overview = (result.get("overview") or {}).get("products")
    specs_block = result.get("specs") if isinstance(result.get("specs"), dict) else {}
    spec_products = specs_block.get("products")
    alias = result.get("products")
    new_alias = list(alias) if isinstance(alias, list) else None
    alias_changed = False
    side_specs = [pd.get("specs") if isinstance(pd, dict) else None for pd in product_data]
    specs_changed = False
    for i in sorted(plan):
        size, new_specs = plan[i]["size"], plan[i]["specs"]
        if isinstance(overview, list) and i < len(overview) and isinstance(overview[i], dict):
            price = sized(overview[i].get("price"), size)
            if price is not None:
                writes.append((overview[i], "price", price))
        if new_specs is not None:
            side_specs[i] = new_specs
            specs_changed = True
            if isinstance(spec_products, list) and i < len(spec_products) and isinstance(spec_products[i], dict):
                writes.append((spec_products[i], "specs", new_specs))
        if new_alias is not None and i < len(new_alias) and isinstance(new_alias[i], dict):
            entry = dict(new_alias[i])
            price = sized(entry.get("price"), size)
            if price is not None:
                entry["price"] = price
            if new_specs is not None:
                entry["specs"] = new_specs
                entry["category_profile"] = _safe_category_profile(entry, category_used)
            if price is not None or new_specs is not None:
                new_alias[i] = entry
                alias_changed = True
    if specs_changed and isinstance(specs_block.get("specs_comparison"), dict):
        rows = _build_specs_rows([{"specs": specs} for specs in side_specs])
        writes.append((specs_block["specs_comparison"], "rows", rows))
    if alias_changed:
        writes.append((result, "products", new_alias))
    return writes


def _rt_drop_units(text: str, rule: Any, counts: Dict[str, int]) -> Optional[str]:
    """One text field: its sentence units, a unit dropped when `rule` names a rule for it;
    the survivors joined by one space, or None when nothing dropped (the field then keeps
    its exact text). Each dropped unit counts once."""
    kept, dropped = [], []
    for unit in _rt_units(text):
        why = rule(unit)
        if why is None:
            kept.append(unit)
        else:
            dropped.append(why)
    for why in dropped:
        counts[why] += 1
    return " ".join(kept) if dropped else None


def _rt_drop_items(items: List[Any], rule: Any, counts: Dict[str, int]) -> Optional[List[Any]]:
    """One list field: each item is a unit (a non-text item is kept); a copy of the kept
    items, or None when nothing dropped. Each dropped item counts once."""
    kept, dropped = [], []
    for item in items:
        why = rule(item) if isinstance(item, str) else None
        if why is None:
            kept.append(item)
        else:
            dropped.append(why)
    for why in dropped:
        counts[why] += 1
    return copy.deepcopy(kept) if dropped else None


def _rt_plan(product_data: Any, comparison: Any, wire: Optional[List[Any]],
             category_used: str) -> Dict[str, Any]:
    """INC-RT1 S1 (spec V3 2.1-2.3): the text plan of one build, computed on COPIES.
    Nothing here writes a caller object, so a fault (the caller's try) leaves the body
    exactly as with the switch OFF. Returns {"rt": the unidentified and unpriced sides
    and the masking patterns (handed to step 6), "comparison": the new value of each
    changed comparison key, "pros_cons": {side: its new pros / cons lists}, "counts": the
    RESULT_TRUTH counters}. A pair of two product dicts only; anything else plans nothing.
    Counting: T3's whole-field wipes (a field whose value changes), then each dropped unit
    once under the first rule that drops it: price (B-a, A-1 included), else size (W2),
    else name (T3 step 5)."""
    counts = {"price": 0, "size": 0, "name": 0, "wiped": 0}
    plan = {"rt": {"unidentified": frozenset(), "unpriced": frozenset(), "masks": []},
            "comparison": {}, "pros_cons": {}, "counts": counts}
    if not (isinstance(product_data, list) and len(product_data) == 2 and isinstance(comparison, dict)
            and all(isinstance(pd, dict) for pd in product_data)):
        return plan
    from app.services import price_service as _ps
    # B-a / T3: the price each side SHOWS (the INC-P2 wire view when the copies exist).
    views = [wire[i][0] if wire else product_data[i].get("price") for i in (0, 1)]
    shown = [_rt_shown(view) for view in views]
    unpriced = frozenset(i for i in (0, 1) if not shown[i])
    unidentified = frozenset(
        i for i in unpriced
        if not _rt_usable_image(product_data[i].get("image_url")) and not _rt_real_review(product_data[i]))
    masks = _rt_mask_forms(product_data)
    plan["rt"] = {"unidentified": unidentified, "unpriced": unpriced, "masks": masks}
    # W2: the priced size of each shown side, fragrances only (the source price is the
    # restored INC-P2 stash when the wire shows it).
    sizes = [None, None]
    if _ps._p2_is_fragrance(category_used):
        for i in (0, 1):
            if shown[i]:
                stash = product_data[i].get("_p2_shown_price")
                restored = bool(wire) and wire[i][3] == "both_shown" and isinstance(stash, dict)
                sizes[i] = _rt_priced_size_ml(stash if restored else product_data[i].get("price"), views[i])
    known = [size for size in sizes if size is not None]
    tokens = [_rt_name_tokens(pd) for pd in product_data]
    distinct = (tokens[0] - tokens[1], tokens[1] - tokens[0])
    phrases = (_rt_name_phrases(product_data[0], distinct[0]), _rt_name_phrases(product_data[1], distinct[1]))

    def names(unit, side):
        # T3 name rule: a positive hit of one of that side's distinctive tokens. FIX1 (narrow
        # only): a hit made of common English words alone counts only when the unit also holds
        # one of that side's name forms whole.
        hits = distinct[side] & _rt_words(unit)
        if not hits or hits - _RT_NAME_COMMON:
            return bool(hits)
        folded = _rt_fold(unit)
        return any(form.search(folded) for form in phrases[side])

    def pair_rule(unit):
        masked = _rt_mask(unit, masks)
        if unpriced and _RT_PRICE_CLAIM_RE.search(masked):
            return "price"
        if known and any(not any(_rt_same_size(size, k) for k in known) for size in _rt_sizes(masked)):
            return "size"
        return None

    def side_rule(i):
        other = 1 - i

        def rule(unit):
            masked = _rt_mask(unit, masks)
            if (unpriced and _RT_PRICE_CLAIM_RE.search(masked)
                    and (i in unpriced or (other in unpriced and names(unit, other)))):
                return "price"
            if sizes[i] is not None:
                found = _rt_sizes(masked)
                if found and not any(_rt_same_size(size, sizes[i]) for size in found):
                    return "size"
            if other in unidentified and names(unit, other):
                return "name"
            return None
        return rule

    new = plan["comparison"]
    # S3 pros / cons: T3 wipes an unidentified side's lists; the unit rules run on the rest.
    for i in (0, 1):
        pros_cons = product_data[i].get("pros_cons")
        if not isinstance(pros_cons, dict):
            continue
        lists = {}
        for key in ("pros", "cons"):
            if key not in pros_cons:
                continue
            if i in unidentified:
                if pros_cons[key] != []:
                    counts["wiped"] += 1
                    lists[key] = []
            elif isinstance(pros_cons[key], list):
                kept = _rt_drop_items(pros_cons[key], side_rule(i), counts)
                if kept is not None:
                    lists[key] = kept
        if lists:
            plan["pros_cons"][i] = lists
    # S4 value_context: per side (a dict; A-1 empties an unpriced side's text) or a legacy
    # shared string (pair-level).
    value_context = comparison.get("value_context")
    if isinstance(value_context, dict):
        updated, changed = copy.deepcopy(value_context), False
        for i in (0, 1):
            key = "product_%d" % i
            if key not in value_context:
                continue
            old = value_context[key]
            if i in unidentified:
                if old != "":
                    counts["wiped"] += 1
                    updated[key], changed = "", True
            elif i in unpriced:
                if isinstance(old, str) and old != "":
                    counts["price"] += 1
                    updated[key], changed = "", True
            elif isinstance(old, str):
                text = _rt_drop_units(old, side_rule(i), counts)
                if text is not None:
                    updated[key], changed = text, True
        if changed:
            new["value_context"] = updated
    elif isinstance(value_context, str):
        if unidentified:
            if value_context != "":
                counts["wiped"] += 1
                new["value_context"] = ""
        else:
            text = _rt_drop_units(value_context, pair_rule, counts)
            if text is not None:
                new["value_context"] = text
    # S5 best_for (per side).
    best_for = comparison.get("best_for")
    if isinstance(best_for, dict):
        updated, changed = copy.deepcopy(best_for), False
        for i in (0, 1):
            key = "product_%d" % i
            if key not in best_for:
                continue
            if i in unidentified:
                if best_for[key] != "":
                    counts["wiped"] += 1
                    updated[key], changed = "", True
            elif isinstance(best_for[key], str):
                text = _rt_drop_units(best_for[key], side_rule(i), counts)
                if text is not None:
                    updated[key], changed = text, True
        if changed:
            new["best_for"] = updated
    # S6 spec advantages (per side) and similar (pair-level).
    specs_comparison = comparison.get("specs_comparison")
    if isinstance(specs_comparison, dict):
        updated, changed = copy.deepcopy(specs_comparison), False
        for i, key in ((0, "product_0_advantages"), (1, "product_1_advantages"), (None, "similar")):
            if key not in specs_comparison:
                continue
            old = specs_comparison[key]
            wipe = bool(unidentified) if i is None else i in unidentified
            if wipe:
                if old != []:
                    counts["wiped"] += 1
                    updated[key], changed = [], True
            elif isinstance(old, list):
                kept = _rt_drop_items(old, pair_rule if i is None else side_rule(i), counts)
                if kept is not None:
                    updated[key], changed = kept, True
        if changed:
            new["specs_comparison"] = updated
    # S7 personalized_insights: an item with a valid product_index is that side's unit,
    # any other item is pair-level; T3 drops the unidentified side's items and every item
    # without a valid index, whatever the item is.
    insights = comparison.get("personalized_insights")
    if isinstance(insights, list):
        kept, removed, dropped = [], False, []
        for item in insights:
            index = item.get("product_index") if isinstance(item, dict) else None
            indexed = isinstance(index, int) and not isinstance(index, bool) and index in (0, 1)
            if unidentified and (not indexed or index in unidentified):
                removed = True
                continue
            text = item.get("insight") if isinstance(item, dict) else None
            why = None
            if isinstance(text, str):
                why = side_rule(index)(text) if indexed else pair_rule(text)
            if why is None:
                kept.append(item)
            else:
                dropped.append(why)
        if removed:
            counts["wiped"] += 1
        for why in dropped:
            counts[why] += 1
        if removed or dropped:
            new["personalized_insights"] = copy.deepcopy(kept)
    # S7b independent_winner_basis, S2 key_tradeoff, S1 winner_reason (pair-level; T3 steps
    # 2-4 empty them; an empty reason ships the qualitative fallback).
    for key in ("independent_winner_basis", "key_tradeoff", "winner_reason"):
        if key not in comparison:
            continue
        old = comparison[key]
        if unidentified:
            if old != "":
                counts["wiped"] += 1
                new[key] = ""
        elif isinstance(old, str):
            text = _rt_drop_units(old, pair_rule, counts)
            if text is not None:
                new[key] = text
    return plan


def _rt_apply(plan: Dict[str, Any], comparison: Dict[str, Any], product_data: List[Dict[str, Any]]) -> bool:
    """INC-RT1 S1: write the plan's new values (comparison keys, and the pros / cons lists
    of the pros_cons dicts the plan read). Key assignments only, so it cannot stop
    half-way. True when any field changed (the RESULT_TRUTH line)."""
    for key, value in plan["comparison"].items():
        comparison[key] = value
    for i, lists in plan["pros_cons"].items():
        product_data[i]["pros_cons"].update(lists)
    return bool(plan["comparison"] or plan["pros_cons"])


def _rt_scoring_step(dimensions: Any, factual_verdict: Any, winner_evidence: Any, rt: Dict[str, Any],
                     product_data: List[Dict[str, Any]], winner_index: int,
                     price_basis: Any = None) -> tuple:  # INC-PCT1: the stamp the caller read
    """INC-RT1 S1 step 6 (spec V3 2.2), the scoring_v2 half of the plan, on copies. With an
    unidentified side: every non-core dim ships caption_key limited_data and winner None,
    the factual verdict is rebuilt with no dims (line1 falls to the price / rating /
    overall sentence; line2 is empty when the runner-up is unidentified) and
    winner_evidence is empty. With an unpriced side only: the winner_evidence items the
    price-claim pattern matches (names masked) are dropped. Returns (dimensions,
    factual_verdict, winner_evidence)."""
    unidentified = rt.get("unidentified") or frozenset()
    if unidentified:
        dims = copy.deepcopy(dimensions)
        for dim in dims:
            if isinstance(dim, dict) and not dim.get("is_core"):
                dim["caption_key"] = "limited_data"
                dim["winner"] = None
        # The verdict reads no scoring_result field but INC-PCT1's stamp (the caller's price_basis,
        # handed on only when a dict); the rebuild ranks no dim.
        verdict = _build_factual_verdict(
            product_data, {"price_basis": price_basis} if isinstance(price_basis, dict) else {},
            winner_index, [], dim_truth=False)
        if isinstance(verdict, dict) and (1 - winner_index) in unidentified:
            verdict["line2"] = ""
        return dims, verdict, []
    if rt.get("unpriced"):
        masks = rt.get("masks") or []
        kept = [item for item in winner_evidence
                if not (isinstance(item, str) and _RT_PRICE_CLAIM_RE.search(_rt_mask(item, masks)))]
        return dimensions, factual_verdict, kept
    return dimensions, factual_verdict, winner_evidence


def _extract_numeric(value) -> float | None:
    """Pull the first numeric out of a spec value like '3349 mAh' / '6 GB' /
    '6.1 inches' / 171. Returns None when no number was found."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if not isinstance(value, str):
        return None
    match = _re_specs.search(r"-?(\d+(?:\.\d+)?)", value)
    return float(match.group(1)) if match else None


def _spec_row_winner(
    field: str,
    p0_value,
    p1_value,
) -> int | str | None:
    """Per-row winner detection. Returns 0/1/'tie'/None.

    Numeric specs: SMALLER wins for `_SPEC_SMALLER_WINS` fields, LARGER
    wins otherwise. String specs: 'tie' on equality; the populated side
    wins when the other side is N/A / null; None otherwise (FE renders
    a neutral row).

    INC-RT1 B-c: with ENABLE_SPEC_SIZE_NO_WINNER ON a field of `_SPEC_SIZE_FIELDS`
    (any case) returns None, a one-sided N/A included.
    """
    if spec_size_no_winner_enabled() and str(field).lower() in _SPEC_SIZE_FIELDS:
        return None
    p0_str = str(p0_value).strip() if p0_value is not None else ""
    p1_str = str(p1_value).strip() if p1_value is not None else ""
    p0_na = p0_str.lower() in _SPEC_NA_TOKENS or p0_value is None
    p1_na = p1_str.lower() in _SPEC_NA_TOKENS or p1_value is None

    if p0_na and p1_na:
        return None
    if p0_na:
        return 1
    if p1_na:
        return 0

    n0 = _extract_numeric(p0_value)
    n1 = _extract_numeric(p1_value)
    if n0 is not None and n1 is not None:
        if abs(n0 - n1) < 1e-9:
            return "tie"
        smaller_wins = field.lower() in _SPEC_SMALLER_WINS
        if smaller_wins:
            return 0 if n0 < n1 else 1
        return 0 if n0 > n1 else 1

    # Both strings, no numeric — tie on equality (case-insensitive); else
    # neutral so the FE renders the row without a winner highlight.
    if p0_str.lower() == p1_str.lower():
        return "tie"
    return None


def _youtube_signal_for_response(pd: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """S3 L2 — surface the YouTube cited review signal in the response reviews
    section, flag-gated. Returns the signal dict when ENABLE_YOUTUBE_SOURCE is
    ON and the product carries one at reviews.youtube_review_signal; None
    otherwise. Rollback-safe: flag OFF -> None even if the 14d cache attached a
    stale signal to the product (mirrors the verdict-prompt scrub)."""
    if os.environ.get("ENABLE_YOUTUBE_SOURCE", "").strip().lower() not in (
        "true", "1", "on", "yes",
    ):
        return None
    if not isinstance(pd, dict):
        return None
    reviews = pd.get("reviews")
    if not isinstance(reviews, dict):
        return None
    signal = reviews.get("youtube_review_signal")
    if isinstance(signal, dict) and signal.get("top_channel"):
        return signal
    return None


def _build_specs_rows(
    products: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Lane 1 L1.9 — build the per-row specs comparison list for design
    Screen 4. Emits one row per spec field that BOTH products have
    populated. Internal metadata fields (`_field_confidence`, etc.) are
    skipped; one-sided fields are skipped (no half-empty rows)."""
    if len(products) < 2:
        return []
    p0_specs = (products[0] or {}).get("specs") or {}
    p1_specs = (products[1] or {}).get("specs") or {}
    if not isinstance(p0_specs, dict) or not isinstance(p1_specs, dict):
        return []

    rows: List[Dict[str, Any]] = []
    # Use p0's key order so the FE renders a deterministic sequence;
    # any fields exclusive to p1 are appended at the end.
    seen: set[str] = set()
    fields = list(p0_specs.keys()) + [k for k in p1_specs.keys() if k not in p0_specs]
    for field in fields:
        if field in _SPEC_INTERNAL_FIELDS or field.startswith("_"):
            continue
        if field in seen:
            continue
        seen.add(field)
        v0 = p0_specs.get(field)
        v1 = p1_specs.get(field)
        if v0 in (None, "") or v1 in (None, ""):
            continue
        rows.append(
            {
                "field": field,
                "p0_value": v0,
                "p1_value": v1,
                "winner": _spec_row_winner(field, v0, v1),
            }
        )
    return rows


def _build_pros_cons_block(
    product: Dict[str, Any],
    is_winner: bool,
) -> Dict[str, Any]:
    """Lane 1 L1.8 — emit the explicit accordion block.

    Sources pros / cons from `product_data[i].pros_cons.{pros,cons}` (the
    primary path used by extraction_service). Caps each side at 4 per
    design Screen 1 height constraint. `is_winner` lets the FE star the
    winner side without re-reading overview.winner.product_index.
    """
    pc = product.get("pros_cons")
    if not isinstance(pc, dict):
        pc = {}
    pros = pc.get("pros") or []
    cons = pc.get("cons") or []
    if not isinstance(pros, list):
        pros = []
    if not isinstance(cons, list):
        cons = []
    return {
        "pros": list(pros)[:4],
        "cons": list(cons)[:4],
        "is_winner": bool(is_winner),
    }


def _safe_compute_applied_shifts(scoring_result: Dict[str, Any]) -> list:
    """Spec § 7a: chip hides itself when applied_shifts is empty list — so
    we ALWAYS return a list (never None). Reads weights_used from the
    first product's scoring entry (both products share the same weights
    per `compute_scores` flow) and the category defaults from the
    scoring_result top-level."""
    try:
        from app.services.scoring_service import _compute_applied_shifts
        scores = (scoring_result or {}).get("scores") or {}
        first = scores.get("product_0") or {}
        weights_used = first.get("weights_used") or {}
        defaults = (scoring_result or {}).get("category_weights") or {}
        return _compute_applied_shifts(weights_used, defaults) or []
    except Exception:  # noqa: BLE001 — never crash the response
        return []


# ---------------------------------------------------------------------------
# Bundle C § 1b A.3.2 — _build_factual_verdict
# ---------------------------------------------------------------------------
# qa-bundle-c D.1.3 confirmed: every probe returned scoring_v2 with NO
# factual_verdict key because the builder never existed. Pure-template fix:
# compose line1 + line2 from existing product_data + scoring_result fields.
# Zero GPT cost. Respects the FIVE critical rules:
#   - no scary copy (no "couldn't" / "try again" / "Failed to")
#   - no backend internals (no coefficients / cap %s / shift math)
#   - no "estimated" / "reference price" / "approximate" leakage
# Strings are short, factual, and presentational.


def _product_name(p: Dict[str, Any]) -> str:
    """Return a short user-facing name. Falls back to brand + name if name
    alone is empty; final fallback 'this product'."""
    name = (p.get("name") or "").strip()
    if name:
        return name
    brand = (p.get("brand") or "").strip()
    return brand if brand else "this product"


def _safe_price_amount(p: Dict[str, Any]) -> Optional[float]:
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


def _safe_rating(p: Dict[str, Any]) -> Optional[float]:
    # A5 — a rating synthesized from scores (derive_rating_from_scores) or
    # estimated by GPT (gpt_review_aggregate) is flagged rating_derived=True and
    # must NEVER drive a verdict claim ("rates higher"/"stars higher"). This is
    # the single chokepoint for BOTH _rating_candidate (verdict line1) and
    # _format_line2 (line2), so one guard makes both honest.
    if p.get("rating_derived") is True:
        return None
    rating = p.get("rating")
    if isinstance(rating, dict):
        rating = rating.get("score") or rating.get("average")
    try:
        r = float(rating) if rating is not None else None
    except (TypeError, ValueError):
        return None
    return r if r is not None else None


def _pct1_per_ml_sizes(products, price_basis):
    """INC-PCT1 (the per-ml view of the sentences): the stamped sizes [sa, sb] when the stamp is
    per_ml, both stamped sizes are valid ints and both shown amounts (float of each price's amount)
    equal the stamped amounts exactly; else None (raw: a stamp that no longer describes the shown
    prices is never used for per-ml text)."""
    if not isinstance(price_basis, dict) or price_basis.get("mode") != "per_ml" or len(products) < 2:
        return None
    sizes, amounts = price_basis.get("sizes_ml"), price_basis.get("amounts")
    if not (isinstance(sizes, (list, tuple)) and isinstance(amounts, (list, tuple))
            and len(sizes) == 2 and len(amounts) == 2):
        return None
    for i in (0, 1):
        size = sizes[i]
        if isinstance(size, bool) or not isinstance(size, int) or not 1 <= size <= 9999:
            return None
        price = products[i].get("price") if isinstance(products[i], dict) else None
        try:
            shown = float(price["amount"])
        except (KeyError, TypeError, ValueError):
            return None
        if shown != amounts[i]:
            return None  # the stamp no longer describes this shown price: raw
    return [sizes[0], sizes[1]]


def _pct1_half_up(value) -> int:
    """INC-PCT1: a Decimal rounded half up to a whole number (49.5 -> 50, where a float round of the
    per-ml division gives 49)."""
    from decimal import Decimal, ROUND_HALF_UP

    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _pct1_price_candidate(products, winner_index, price_basis, w, r) -> Dict[str, Any]:
    """INC-PCT1: the price candidate under a stamp (R1-R4, R7). w, r = the winner's and the runner's
    shown amounts. The per-ml view compares per ml (W * sr <= R * sw: the winner is cheaper); any
    other stamp is raw (W <= R). "stated" = 100 * |W' - R'| / R' rounded half up, the base ALWAYS
    the runner's basis amount (the dearer one for a saving, the cheaper one for a premium);
    "magnitude" and "pct" stay (hi - lo) / hi over the basis amounts, so the race against the
    rating and dim candidates keeps its scale."""
    from decimal import Decimal

    sizes = _pct1_per_ml_sizes(products, price_basis)
    sw, sr = (1, 1) if sizes is None else (sizes[winner_index], sizes[1 - winner_index])
    w_dec, r_dec = Decimal(str(w)) * sr, Decimal(str(r)) * sw
    w_basis, r_basis = w / sw, r / sr
    lo, hi = min(w_basis, r_basis), max(w_basis, r_basis)
    pct = (hi - lo) / hi
    stated = _pct1_half_up(abs(w_dec - r_dec) * 100 / r_dec)
    return {"magnitude": pct, "kind": "price", "winner_cheaper": w_dec <= r_dec, "pct": pct,
            "stated": stated, "per_ml": sizes is not None}


def _pct1_line2_saving(products, winner_index, sizes) -> Optional[int]:
    """INC-PCT1 (R6): the runner's per-ml saving on the winner's per-ml amount,
    100 * (W * sr - R * sw) / (W * sr) rounded half up; None unless the runner is cheaper per ml."""
    from decimal import Decimal

    w = _safe_price_amount(products[winner_index])
    r = _safe_price_amount(products[1 - winner_index])
    if w is None or r is None:
        return None
    sw, sr = sizes[winner_index], sizes[1 - winner_index]
    w_dec, r_dec = Decimal(str(w)) * sr, Decimal(str(r)) * sw
    if not r_dec < w_dec:
        return None
    return _pct1_half_up((w_dec - r_dec) * 100 / w_dec)


# INC-PCT1: price_basis (a stamp) adds the stated number on the runner's amount; None: today's dict.
def _price_candidate(products: List[Dict[str, Any]], winner_index: int,
                     price_basis: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """Build the price-gap candidate fact. Magnitude is the % difference
    between the two prices (0.0–1.0). Returns None if either price missing."""
    if len(products) < 2:
        return None
    pa = _safe_price_amount(products[0])
    pb = _safe_price_amount(products[1])
    if pa is None or pb is None:
        return None
    lo, hi = min(pa, pb), max(pa, pb)
    if hi <= 0:
        return None
    pct = (hi - lo) / hi
    winner_price = (pa, pb)[winner_index]
    runner_price = (pa, pb)[1 - winner_index]
    winner_is_cheaper = winner_price <= runner_price
    if isinstance(price_basis, dict):
        # INC-PCT1: a stamp (raw or per_ml) states the percentage on the runner's amount
        return _pct1_price_candidate(products, winner_index, price_basis, winner_price, runner_price)
    return {
        "magnitude": pct,
        "kind": "price",
        "winner_cheaper": winner_is_cheaper,
        "pct": pct,
    }


def _rating_candidate(products: List[Dict[str, Any]], winner_index: int) -> Optional[Dict[str, Any]]:
    """Build the rating-gap candidate fact. Magnitude is the absolute star
    difference normalized to 0–1 (divide by 5)."""
    if len(products) < 2:
        return None
    ra = _safe_rating(products[0])
    rb = _safe_rating(products[1])
    if ra is None or rb is None:
        return None
    diff = abs(ra - rb)
    if diff <= 0.0:
        return None
    winner_rating = (ra, rb)[winner_index]
    runner_rating = (ra, rb)[1 - winner_index]
    winner_higher = winner_rating >= runner_rating
    return {
        "magnitude": diff / 5.0,  # normalize to compare with other candidates
        "kind": "rating",
        "winner_higher": winner_higher,
        "stars_diff": diff,
    }


def _top_dim_candidate(
    dimensions: List[Dict[str, Any]],
    winner_index: int,
    *,
    skip_null_winner: bool = False,
) -> Optional[Dict[str, Any]]:
    """Build the dim-margin candidate fact for the WINNER's strongest dim.
    Skips price + reviews (they're already covered by dedicated candidates)
    so this fires for category-specific dims like build_quality / performance.

    INC-RT1 (ENABLE_DIM_WINNER_TRUTH): `skip_null_winner` also skips a dim whose
    `winner` key is present and None (a dim without the key ranks as today)."""
    if not dimensions:
        return None
    best = None
    best_margin = 0.0
    for d in dimensions:
        key = d.get("key", "")
        if key in ("price", "reviews", "value"):
            continue
        if skip_null_winner and "winner" in d and d["winner"] is None:
            continue
        sa = d.get("score_a")
        sb = d.get("score_b")
        if sa is None or sb is None:
            continue
        margin = sb - sa if winner_index == 1 else sa - sb
        if margin > best_margin:
            best_margin = margin
            best = d
    if best is None or best_margin <= 0:
        return None
    return {
        "magnitude": best_margin / 100.0,  # normalize to compare with other candidates
        "kind": "dim",
        "label": best.get("label", best.get("key", "")).strip(),
        "margin": best_margin,
    }


def _runner_up_dim_candidate(
    dimensions: List[Dict[str, Any]],
    winner_index: int,
    *,
    skip_null_winner: bool = False,
) -> Optional[Dict[str, Any]]:
    """Find the dim where the RUNNER-UP beats the winner by the largest
    margin. Used by line2.

    INC-RT1 (ENABLE_DIM_WINNER_TRUTH): `skip_null_winner` skips a dim whose
    `winner` key is present and None (a dim without the key ranks as today)."""
    if not dimensions:
        return None
    runner_index = 1 - winner_index
    best = None
    best_margin = 0.0
    for d in dimensions:
        if skip_null_winner and "winner" in d and d["winner"] is None:
            continue
        sa = d.get("score_a")
        sb = d.get("score_b")
        if sa is None or sb is None:
            continue
        margin = (sa - sb) if runner_index == 0 else (sb - sa)
        if margin > best_margin:
            best_margin = margin
            best = d
    if best is None or best_margin <= 0:
        return None
    return {
        "kind": best.get("key", "dim"),
        "label": best.get("label", best.get("key", "")).strip(),
        "margin": best_margin,
    }


# S3 L3.3 — review-density (YouTube attention) as a CITED factual_verdict fact.
# Flag-gated on ENABLE_YOUTUBE_SOURCE so a 14d-cache-carried signal can't leak
# into the verdict after a rollback (mirrors L2's scrub). Only fires when the
# winner has DECISIVELY more attention than the runner-up — a small gap is not a
# fact worth stating. Cites the channel + a humanized count; NEVER a raw integer
# view count, NEVER the word "estimated".
_YT_DENSITY_MIN_VIEWS = 10_000
_YT_DENSITY_DOMINANCE_RATIO = 3.0


def _youtube_source_enabled_rb() -> bool:
    return os.environ.get("ENABLE_YOUTUBE_SOURCE", "").strip().lower() in (
        "true", "1", "on", "yes",
    )


def _humanize_views(n: int) -> str:
    """Compact human view figure: 2_400_000 -> '2.4M', 12_500 -> '12.5K',
    900 -> '900'. Local to response_builder (L2's _humanize_count lives in
    extraction_service; keeping a private copy avoids a cross-module import and
    survives independent of merge order)."""
    try:
        n = int(n)
    except (TypeError, ValueError):
        return "0"
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M".replace(".0M", "M")
    if n >= 1_000:
        return f"{n / 1_000:.1f}K".replace(".0K", "K")
    return str(n)


def _yt_signal_for(p: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Read L2's youtube_review_signal off a product, flag-gated. None when the
    flag is off / signal absent / malformed."""
    if not _youtube_source_enabled_rb():
        return None
    reviews = p.get("reviews")
    if not isinstance(reviews, dict):
        return None
    sig = reviews.get("youtube_review_signal")
    if isinstance(sig, dict) and sig.get("top_channel"):
        return sig
    return None


def _yt_views(sig: Optional[Dict[str, Any]]) -> int:
    if not isinstance(sig, dict):
        return 0
    try:
        return int(sig.get("total_views") or 0)
    except (TypeError, ValueError):
        return 0


def _review_density_candidate(
    products: List[Dict[str, Any]],
    winner_index: int,
) -> Optional[Dict[str, Any]]:
    """S3 L3.3 — build a CITED review-density candidate fact for the WINNER when
    the winner has decisively more YouTube review attention than the runner-up.
    Returns None when the flag is off, either signal is absent, or the gap isn't
    decisive (so we never state a meaningless 'more reviews' claim).

    Magnitude is normalized into the same 0–1 band the other candidates use so
    it competes fairly for line1. The candidate carries the channel + humanized
    count for citation — never a raw integer."""
    if len(products) < 2:
        return None
    sig_w = _yt_signal_for(products[winner_index])
    sig_r = _yt_signal_for(products[1 - winner_index])
    if sig_w is None:
        return None
    vw = _yt_views(sig_w)
    vr = _yt_views(sig_r)
    if vw < _YT_DENSITY_MIN_VIEWS:
        return None
    denom = max(vr, _YT_DENSITY_MIN_VIEWS / _YT_DENSITY_DOMINANCE_RATIO)
    if vw < denom * _YT_DENSITY_DOMINANCE_RATIO:
        return None  # winner's lead isn't decisive
    return {
        # Scale the gap into ~0–1 so it ranks against price/rating/dim. A 3×+
        # dominance lands ~0.5–0.9; cap at 1.0.
        "magnitude": min(1.0, (vw / denom) / 10.0 + 0.3),
        "kind": "review_density",
        "channel": (sig_w.get("top_channel") or "").strip(),
        "views_human": _humanize_views(vw),
        "video_count": sig_w.get("video_count") or 0,
    }


def _format_line1(
    winner_name: str,
    candidate: Dict[str, Any],
) -> str:
    """Render the winner-anchored line1 from the largest-magnitude candidate.
    Strings are concise + presentational; honor the FIVE critical rules."""
    kind = candidate["kind"]
    if kind == "review_density":
        ch = candidate.get("channel", "")
        views = candidate.get("views_human", "")
        cite = f", led by {ch}" if ch else ""
        return f"{winner_name} draws far more reviewer attention (~{views} YouTube views{cite})."
    if kind == "price":
        if "stated" in candidate:
            # INC-PCT1 (R1-R4): the stated number is taken on the runner's amount (a stamp only)
            n = candidate["stated"]
            if candidate.get("per_ml"):
                if candidate["winner_cheaper"]:
                    return f"{winner_name} comes in {n}% cheaper per ml."
                return f"{winner_name} carries a {n}% price premium per ml."
            if candidate["winner_cheaper"]:
                return f"{winner_name} comes in {n}% cheaper."
            return f"{winner_name} carries a {n}% price premium for the upgrade."
        pct = round(candidate["pct"] * 100)
        if candidate["winner_cheaper"]:
            return f"{winner_name} comes in {pct}% cheaper."
        return f"{winner_name} carries a {pct}% price premium for the upgrade."
    if kind == "rating":
        diff = round(candidate["stars_diff"], 1)
        if candidate["winner_higher"]:
            return f"{winner_name} earns {diff} more stars from reviewers."
        return f"{winner_name} edges ahead despite slightly lower reviews."
    if kind == "dim":
        label = candidate["label"] or "its strongest dimension"
        return f"{winner_name} leads on {label}."
    return f"{winner_name} comes out on top."


def _format_line2(
    runner_name: str,
    candidate: Optional[Dict[str, Any]],
    products: List[Dict[str, Any]],
    winner_index: int,
    price_basis: Optional[Dict[str, Any]] = None,  # INC-PCT1: the stamp (None: today's code)
) -> str:
    """Render the runner-up counter-fact. If a dim candidate exists, anchor
    on it. Otherwise fall back to price (if runner-up is cheaper) or a
    neutral 'still worth a look' phrasing."""
    if candidate is not None:
        label = candidate["label"] or "its strongest area"
        if candidate.get("kind") in ("price", "value") and _pct1_per_ml_sizes(products, price_basis) is not None:
            # INC-PCT1 (the adversary's M2): the Price and Value rows are per ml in the per-ml view: say so
            return f"{runner_name} pulls ahead on {label} per ml."
        return f"{runner_name} pulls ahead on {label}."
    # Fallback to price — runner-up may be cheaper even if winner wins overall.
    pa = _safe_price_amount(products[0])
    pb = _safe_price_amount(products[1])
    per_ml_sizes = _pct1_per_ml_sizes(products, price_basis)  # INC-PCT1: None = raw (today's code)
    if per_ml_sizes is not None:
        # INC-PCT1 (R6): a per-ml pair states only a per-ml saving, and only when the runner is
        # cheaper per ml; never a raw saving claim (the rating and neutral lines below as today).
        saving = _pct1_line2_saving(products, winner_index, per_ml_sizes)
        if saving is not None:
            return f"{runner_name} stays {saving}% lighter on the wallet per ml."
    elif pa is not None and pb is not None:
        runner_price = (pa, pb)[1 - winner_index]
        winner_price = (pa, pb)[winner_index]
        if runner_price < winner_price:
            if isinstance(price_basis, dict):
                # PCT-F1b: under a stamp (raw here) the saving is line2's per-ml rule with sizes 1 and 1,
                # as _pct1_price_candidate does with sizes (1, 1): Decimal half up on the winner's dearer amount (the block's LESS).
                saving = _pct1_line2_saving(products, winner_index, (1, 1))
                if saving is not None:  # always: Decimal(str(x)) keeps the order of the two floats
                    return f"{runner_name} stays {saving}% lighter on the wallet."
            pct = round((winner_price - runner_price) / winner_price * 100)
            return f"{runner_name} stays {pct}% lighter on the wallet."
    # Fallback to rating mention
    ra = _safe_rating(products[0])
    rb = _safe_rating(products[1])
    if ra is not None and rb is not None:
        runner_rating = (ra, rb)[1 - winner_index]
        winner_rating = (ra, rb)[winner_index]
        if runner_rating > winner_rating:
            return f"{runner_name} rates a touch higher with shoppers."
    # Neutral fallback — comparable across the board.
    return f"{runner_name} stays in the conversation as a close alternative."


def _build_factual_verdict(
    products: List[Dict[str, Any]],
    scoring_result: Dict[str, Any],
    winner_index: int,
    dimensions: Optional[List[Dict[str, Any]]] = None,
    *,
    dim_truth: Optional[bool] = None,
) -> Optional[Dict[str, Any]]:
    """Bundle C § 1b — compose factual_verdict.line1 + .line2 from existing
    fields. Pure template, zero GPT cost.

    line1 = winner declaration anchored on the strongest factual delta
            (price gap %, rating gap stars, or top winner-dim margin).
    line2 = runner-up counter-fact anchored on their strongest winning
            dim (or a price/rating fallback if no dim margin found).

    Returns None when fewer than 2 products are supplied (defensive — the
    caller already short-circuits this case in _build_scoring_v2).

    INC-RT1 (ENABLE_DIM_WINNER_TRUTH, default OFF): `dim_truth` None reads the
    switch here, per call; ON, line1 and line2 skip a dim whose `winner` key is
    present and None (a dim without the key ranks as today)."""
    if len(products) < 2:
        return None
    dimensions = dimensions or []
    skip_null_winner = bool(dim_winner_truth_enabled() if dim_truth is None else dim_truth)
    # INC-PCT1: the price basis compute_scores stamped (kept only when a dict); the sentences
    # follow the stamp and never read the switch.
    price_basis = scoring_result.get("price_basis") if isinstance(scoring_result, dict) else None
    if not isinstance(price_basis, dict):
        price_basis = None

    winner_name = _product_name(products[winner_index])
    runner_name = _product_name(products[1 - winner_index])

    # Gather candidate facts for line1, pick the largest-magnitude one.
    # S3 L3.3 — review-density (YouTube attention) joins as a CITED candidate,
    # flag-gated on ENABLE_YOUTUBE_SOURCE. It competes on normalized magnitude;
    # a decisive review-attention gap can anchor line1, otherwise the existing
    # price/rating/dim facts win.
    candidates = [c for c in (
        _price_candidate(products, winner_index, price_basis=price_basis),  # INC-PCT1
        _rating_candidate(products, winner_index),
        _top_dim_candidate(dimensions, winner_index, skip_null_winner=skip_null_winner),
        _review_density_candidate(products, winner_index),
    ) if c is not None]

    if candidates:
        candidates.sort(key=lambda c: c["magnitude"], reverse=True)
        line1 = _format_line1(winner_name, candidates[0])
    else:
        # Sparse-data fallback — neither price nor rating nor a usable dim
        # margin. Keep it presentational and non-scary.
        line1 = f"{winner_name} edges ahead on the overall picture."

    # line2 — runner-up's strongest counter-fact.
    runner_dim = _runner_up_dim_candidate(dimensions, winner_index, skip_null_winner=skip_null_winner)
    line2 = _format_line2(runner_name, runner_dim, products, winner_index, price_basis=price_basis)  # INC-PCT1

    return {"line1": line1, "line2": line2}


def _confidence_legs_and_details(
    product_data: List[Dict[str, Any]],
    precomputed: Optional[Dict[str, Any]] = None,
) -> tuple[Dict[str, str], Dict[str, Dict[str, Any]]]:
    """Lane 1 L1.6 — compute the per-leg confidence + evidence dicts for
    scoring_v2. Wraps the existing `compute_confidence` so callers get
    the same legs as `overview.confidence` plus an FE-friendly
    `confidence_details` shape (sources_count, method_p0/method_p1,
    review counts, verified spec %).

    Defensive — never raises. Falls back to all-weak legs + empty detail
    dicts if `compute_confidence` blows up on unexpected input.
    """
    if precomputed is not None:
        conf = precomputed  # W4-7 Part B — the builder's single computation
    else:
        try:
            conf = compute_confidence(product_data) or {}
        except Exception:  # noqa: BLE001 — wrapper must never crash the response
            conf = {}

    legs = conf.get("legs") or {"price": "weak", "reviews": "weak", "specs": "weak"}

    # Per-leg evidence — match the existing `overview.confidence` shape
    # one-for-one so the FE can read either surface. Use plural
    # `sources_count` per the design plan (Screen 1 sheet calls it
    # "sources"); the legacy singular `source_count` stays on
    # `overview.confidence.price` for backwards-compat.
    price_legacy = conf.get("price") or {}
    rating_legacy = conf.get("rating") or {}
    specs_legacy = conf.get("specs") or {}

    # Pull per-product source methods to expose on the price detail card.
    p0 = (product_data[0] if product_data else {}) or {}
    p1 = (product_data[1] if len(product_data) > 1 else {}) or {}
    method_p0 = ((p0.get("price") or {}) if isinstance(p0.get("price"), dict) else {}).get("source_method")
    method_p1 = ((p1.get("price") or {}) if isinstance(p1.get("price"), dict) else {}).get("source_method")

    confidence_details = {
        "price": {
            "sources_count": price_legacy.get("source_count", 0),
            "method": price_legacy.get("method"),
            "method_p0": method_p0,
            "method_p1": method_p1,
            "freshness": price_legacy.get("freshness"),
        },
        "reviews": {
            "review_count": rating_legacy.get("review_count", 0),
            "source": rating_legacy.get("source"),
            "verified": bool(rating_legacy.get("verified")),
        },
        "specs": {
            "verified_pct": specs_legacy.get("verified_pct", 0),
            "citation_count": specs_legacy.get("citation_count", 0),
        },
    }
    return legs, confidence_details


def _build_scoring_v2(
    product_data: List[Dict[str, Any]],
    scoring_result: Dict[str, Any],
    category: str,
    winner_index: int,
    *,
    honest_null: bool = True,
    single_margin: bool = False,
    precomputed_confidence: Optional[Dict[str, Any]] = None,
    _rt: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """Bundle E § Decision 2 — emit calibrated overall_score + dimensions[].
    Backward-compatible: lives alongside legacy `scoring` key for one release.

    W4-4 — with ENABLE_HONEST_PARTIAL_SCORING ON (and `honest_null`), an absent
    `overall` returns None instead of the fabricated 70/69 pair. The builder
    passes `honest_null` only for a partial response (metadata.partial is True);
    the `len < 2 → {}` guard fires first in both flag states.

    W4-12 — `single_margin` (default False, so direct callers keep today's
    value; the builder passes the ENABLE_SINGLE_VERDICT_MARGIN state) makes
    `win_margin` the PRE-nudge calibrated gap (ties -> 0). The nudged
    `overall_score` pair is unchanged (the phones crown from it).

    INC-RT1 -- `_rt` (private; only the ENABLE_RESULT_TEXT_TRUTH site of the builder passes
    it) runs step 6 through the module global `_rt_scoring_step` on the dims, the factual
    verdict and winner_evidence; a fault keeps the flag-OFF values, marks
    `_rt["scoring_fault"]` (the builder then writes no text) and logs ONE WARNING."""
    if len(product_data) < 2:
        return {}
    if honest_null and _honest_partial_scoring_enabled() and _scoring_overall_absent(scoring_result):
        return None
    raw_a = scoring_result.get("scores", {}).get("product_0", {}).get("overall", 50)
    raw_b = scoring_result.get("scores", {}).get("product_1", {}).get("overall", 50)
    score_a = calibrate_score(raw_a)
    score_b = calibrate_score(raw_b)
    # S3 L3 v2 [gate finding A] — CALIBRATION-COLLAPSE invariant. The FE derives
    # the winner SOLELY from (product_a >= product_b) ? 0 : 1 (ResultsScreen.tsx),
    # never from winner_idx. calibrate_score = int(round(70+(raw-50)*0.5)) collapses
    # any sub-~2pt raw gap to product_a == product_b, so a genuine product_1 win by
    # a small margin → calibrated tie → the FE `>=` crowns product_0 while the
    # verdict/evidence/name/recommendation all say product_1. v2 (A1 band +
    # magnitude-awareness near-ties + ±4 authority) makes this the modal outcome.
    # ENFORCE argmax(score_a, score_b) == winner_index. Default: nudge the LOSER
    # strictly below the winner (winner keeps its honest calibrated score).
    #
    # [gate re-review — floor-edge hole] At the band FLOOR (both calibrate to 60)
    # the loser-lower can't separate: max(60, min(60, 59)) == 60 == winner → still
    # a tie → FE crowns the loser. calibrate is monotonic, so the floor is the ONE
    # sub-case the loser-nudge can't fix. Unreachable on default flags (A1 → overall
    # ≥~41 → calibrated ≥~66), but DISABLE_DIM_NORM_DAMPENING's legacy 30-100 band
    # reaches it → the bug resurfaces. So when the WINNER sits at/below the floor,
    # RAISE the winner above the loser instead (clamp to the calibration ceiling).
    # The invariant holds on BOTH flag paths.
    if score_a is not None and score_b is not None and winner_index in (0, 1):
        from app.services.scoring_service import (
            _CALIBRATION_FLOOR as _floor,
            _CALIBRATION_CEILING as _ceil,
        )
        win_score = score_a if winner_index == 0 else score_b
        los_score = score_b if winner_index == 0 else score_a
        if win_score <= los_score:  # tie or inverted — must separate
            if win_score <= _floor:
                # Can't push the loser below the floor → raise the winner instead.
                new_win = min(_ceil, los_score + 1)
            else:
                new_win = win_score  # winner stays honest; lower the loser below it
            new_los = max(_floor, min(los_score, new_win - 1))
            if winner_index == 0:
                score_a, score_b = new_win, new_los
            else:
                score_b, score_a = new_win, new_los
    # INC-RT1 (ENABLE_DIM_WINNER_TRUTH, default OFF): read ONCE per scoring_v2 build and
    # handed to the dims and to the factual verdict, so both see the same value.
    dim_truth = dim_winner_truth_enabled()
    dimensions = build_dimensions_v2(product_data, scoring_result, category, dim_truth=dim_truth)
    # Bundle C § 1b A.3.2 — compose factual_verdict from existing fields.
    # Pure template, zero GPT cost. qa-bundle-c D.1.3 confirmed missing.
    factual_verdict = _build_factual_verdict(
        product_data, scoring_result, winner_index, dimensions, dim_truth=dim_truth
    )
    # Lane 1 L1.6 — surface the existing per-leg confidence on scoring_v2
    # so the design Screen 1 confidence pills + tap-to-reveal sheet can
    # read the data directly off the v2 payload. Mirrors
    # `overview.confidence` — the upstream `compute_confidence(...)` call
    # in structured_comparison_service already computes the legs + per-
    # leg evidence dicts; we just thread them through.
    confidence_legs, confidence_details = _confidence_legs_and_details(
        product_data, precomputed=precomputed_confidence,
    )
    # S3 L3.4 — surface the qualitative winner_evidence the scoring layer
    # produced (L3.2 price authority + L3.3 review density). Always a list of
    # short strings (never coefficients/caps/% per no_backend_internals_in_reveals);
    # coerce defensively so a malformed scoring_result can't ship a non-list.
    raw_evidence = scoring_result.get("winner_evidence")
    winner_evidence = (
        [str(e) for e in raw_evidence] if isinstance(raw_evidence, list) else []
    )
    if _rt is not None:
        # INC-RT1 step 6 (spec V3 2.2): through the module global, on copies; a fault keeps
        # the flag-OFF dims, verdict and evidence and marks _rt for the builder.
        try:
            dimensions, factual_verdict, winner_evidence = _rt_scoring_step(
                dimensions, factual_verdict, winner_evidence, _rt, product_data, winner_index,
                price_basis=scoring_result.get("price_basis"))  # INC-PCT1: the stamp it read
        except Exception as _rt_exc:  # noqa: BLE001 -- the flag-OFF scoring_v2 ships
            logger.warning("RESULT_TRUTH scoring skipped: %s", type(_rt_exc).__name__)
            _rt["scoring_fault"] = True
    scoring_v2 = {
        "overall_score": {
            "product_a": score_a,
            "product_b": score_b,
            "winner_idx": winner_index,
        },
        "win_margin": (
            _calibrated_gap(scoring_result) if single_margin else abs(score_a - score_b)
        ),
        "dimensions": dimensions,
        "factual_verdict": factual_verdict,
        # S3 L3.4 — qualitative reasons backing the winner pick (price
        # authority / Bahrain availability / review density). Empty list when
        # the comparison had no discriminating real-data evidence.
        "winner_evidence": winner_evidence,
        # Bundle C v1 hot-fix (round 2) — HeroRings.tsx reads
        # scoring_v2.comparison_quality per spec § 2e for weird-mode em-dash.
        # Also surface in scoring_v2 (in addition to metadata.comparison_quality
        # from the first hot-fix round) so both consumers see it.
        "comparison_quality": _safe_detect_comparison_quality(product_data),
        # Bundle C v1 hot-fix (round 2) — spec § 7b: scoring_v2.personalization
        # contains the chip's applied_shifts contract. ALWAYS emit the
        # personalization wrapper with applied_shifts as a list (empty
        # when no priorities/no shifts) so the frontend can iterate
        # safely.
        "personalization": {
            "applied_shifts": _safe_compute_applied_shifts(scoring_result),
        },
        # Lane 1 L1.6 — confidence_legs is the pill-row enum dict
        # ({price/reviews/specs: strong|acceptable|weak}); confidence_details
        # exposes the per-leg evidence (source counts, methods, review
        # counts, verified spec %).
        "confidence_legs": confidence_legs,
        "confidence_details": confidence_details,
    }

    # Bundle C § 1b diagnostic — log when scoring_v2 ships without a populated
    # factual_verdict (current state per § 1b — builder missing entirely).
    # Confirms whether the builder is genuinely absent vs gated by a flag,
    # and surfaces winner + price/rating context to diagnose root cause.
    if _factual_verdict_diag_enabled() and not _factual_verdict_present_in_scoring_v2(scoring_v2):
        try:
            product_summary = [
                (
                    p.get("name"),
                    (p.get("price") or {}).get("amount") if isinstance(p.get("price"), dict) else p.get("price"),
                    p.get("rating"),
                )
                for p in product_data
            ]
        except Exception:  # noqa: BLE001 — diagnostic must never raise
            product_summary = "<unavailable>"
        logger.warning(
            "FACTUAL_VERDICT_DIAGNOSTIC scoring_v2_emitted_without_factual_verdict winner_index=%s products=%s",
            winner_index,
            product_summary,
        )

    return scoring_v2


def _name_at_index(product_names, idx) -> str:
    """Issue #99 — safe product-name lookup. Legacy fixtures ship an empty
    `product_names`, so every winner/loser lookup must degrade to "" rather
    than raise IndexError."""
    if not isinstance(product_names, list):
        return ""
    if not isinstance(idx, int) or idx < 0 or idx >= len(product_names):
        return ""
    name = product_names[idx]
    return name if isinstance(name, str) else ""


def _QUALITATIVE_WINNER_REASON(winner_name: str) -> str:
    """Issue #99 — THE qualitative winner-reason fallback. Single source: the
    scrub-empty fallback and the mismatch repair must emit the SAME string, or
    two surfaces reading the same row would disagree on the reason text.

    Score-safe: no margin, no number — `has_score_internals` returns False and
    `strip_score_internals` leaves it unchanged, so routing it through the
    existing scrub is a no-op."""
    return (
        f"{winner_name} is the stronger overall pick." if winner_name
        else "The stronger overall pick."
    )


# M18 CD-ci-truth-11 / PO-prompts-07-marker — the internal fabrication-provenance
# marker value. Tier 3 outputs are tagged inference_source="model_knowledge"
# (spec §2f) for QA/dashboards ONLY; it must NEVER reach the serialized API
# response. Pinned by
# tests/test_extraction_prompt_bundle_c.py::test_response_builder_strips_inference_source.
_INFERENCE_MARKER_VALUE = "model_knowledge"


def _strip_inference_markers(obj) -> None:
    """Recursively strip the internal inference-provenance marker from the
    assembled response, IN PLACE (preserves object identity for every dict the
    builder already mutated in place — rating, price-pending, pros/cons).

    Drops:
    - any dict key whose name contains "inference_source" (e.g.
      "processor_inference_source", "inference_source"), whatever its value;
    - any dict entry / list item whose value is the internal marker string
      "model_knowledge" (e.g. a bare {"source": "model_knowledge"}).

    Belt-and-braces: applied to the WHOLE result at the single exit of
    build_comparison_response, so the marker cannot leak through any
    projection (products alias, overview, specs block, metadata).
    """
    if isinstance(obj, dict):
        _doomed = [
            k for k, v in obj.items()
            if (isinstance(k, str) and "inference_source" in k)
            or (isinstance(v, str) and v == _INFERENCE_MARKER_VALUE)
        ]
        for k in _doomed:
            del obj[k]
        for v in obj.values():
            _strip_inference_markers(v)
    elif isinstance(obj, list):
        obj[:] = [
            v for v in obj
            if not (isinstance(v, str) and v == _INFERENCE_MARKER_VALUE)
        ]
        for v in obj:
            _strip_inference_markers(v)


def build_comparison_response(
    *,
    product_data: Optional[List[Dict[str, Any]]] = None,
    products: Optional[List[Dict[str, Any]]] = None,
    comparison: Optional[Dict[str, Any]] = None,
    scoring_result: Optional[Dict[str, Any]] = None,
    product_names: Optional[List[str]] = None,
    tradeoffs: Optional[List[Dict]] = None,
    confidence: Optional[Dict] = None,
    verdict_validation: Optional[Dict] = None,
    user_preferences: Optional[Dict[str, Any]] = None,
    from_cache: bool = False,
    query: str = "",
    region: str = "bahrain",
    category_used: str = "",
    category_switched: bool = False,
    original_category: Optional[str] = None,
    total_cost: float = 0.0,
    api_calls: int = 0,
    gpt_calls: int = 0,
    serper_calls: int = 0,
    elapsed_seconds: float = 0.0,
    metadata: Optional[Dict[str, Any]] = None,
    cohort_summary: Optional[Dict[str, Any]] = None,
    openai_usage: Optional[Dict[str, Any]] = None,
    _single_margin: Optional[bool] = None,
    product_categories: Optional[List[Optional[str]]] = None,
    kb_views: Optional[List[Any]] = None,
    output_lang: Optional[str] = None,
) -> Dict[str, Any]:
    """Build the full structured comparison response.

    This is used by both compare_from_text() and compare_from_text_streaming()
    to avoid duplicating ~100 lines of response assembly.

    Bundle D Task 2.B.1 (B.0):
    - `products` is accepted as an alias for `product_data` (FE-friendly
      naming). Pass either; if both are passed `products` wins.
    - `metadata` kwarg accepts a dict whose keys are merged onto the
      auto-built `response["metadata"]` after assembly. Callers can use
      it to inject overrides like `{"comparison_quality": "weird"}`
      without unpicking the full positional spec.
    - All other positional-style params now have defaults so a minimal
      call (just `products` + `comparison`) works for unit tests and
      lightweight callers. Production callers still pass everything.

    Phase 3.1 — `cohort_summary` ({"peer_count": int, "governorate": str})
    is attached at the response ROOT when present and shape-valid. The FE
    ResultsScreen reads `result.cohort_summary` to render the cohort proof
    line ("N shoppers in {governorate} leaned the same way"). The orchestrator
    decides WHEN to pass it (gated by ENABLE_COHORT_PERSONALIZATION + cohort
    match quality via _build_cohort_summary); the builder defensively
    re-validates so a malformed/zero/blank value is OMITTED (the badge hides
    when peer_count <= 0 or governorate is blank).

    W4-12 (K12) — `_single_margin` is PRIVATE: None (the default, every
    ordinary caller) reads ENABLE_SINGLE_VERDICT_MARGIN once per build;
    `compare_from_text_streaming` (its only production caller that passes it)
    reads the flag ONCE per stream and routes the value here, so the SSE
    `verdict` frame and `complete` can never disagree on the margin. Tests may
    pass it.

    B1 (S80) -- `product_categories` is the per-product category pair captured by
    the orchestrator BEFORE the pair-category write-back (so a cross-category pair
    is still visible here). It is read only under ENABLE_RESULT_STATUS_METADATA
    (default OFF, read per call at the stamp below); with the flag OFF it is unused
    and the body is byte-identical. The stamp writes additive `metadata` keys only
    and never moves the crown (`winner_index`, `overview.winner.product_index`,
    `scoring_v2.overall_score`); B2 (ENABLE_RESULT_GATE) decides refusals.

    S81-11b -- `kb_views` is the per-slot KB view pair the orchestrator's KB-first
    hook already holds; it is read only under ENABLE_RESULT_AGGREGATES (default OFF,
    read per call at the stamp) for the additive `metadata.aggregates`.
    S81-18b -- `output_lang` is the request's language; it is read only under
    ENABLE_STORE_LABEL (default OFF, read per call at the price-dict pass) for the
    additive `price.store_label` (ar -> the AR label, else EN).
    """
    # Resolve product_data / products alias
    if products is not None and product_data is None:
        product_data = products
    if product_data is None:
        product_data = []

    # Provide safe defaults for the dict-shape kwargs
    if comparison is None:
        comparison = {}
    if scoring_result is None:
        scoring_result = {}
    if product_names is None:
        product_names = [p.get("name", "") for p in product_data]
    if tradeoffs is None:
        tradeoffs = []
    if confidence is None:
        confidence = {}
    if verdict_validation is None:
        verdict_validation = {}
    # H1 fix: prefer the deterministic scoring winner over GPT's. GPT's
    # comparison["winner_index"] is prose-derived and can disagree with the
    # calibrated math, which previously caused a visible contradiction
    # between overview.winner.product_index (was GPT) and
    # scoring_v2.overall_score.winner_idx (always deterministic). Fall back
    # to GPT only when scoring did not produce a winner (legacy fixtures
    # or scoring-disabled mode).
    #
    # M21 #110 — the repair that used to live inline HERE (and again at the
    # `_scrubbed_*` composition below) moved WHOLE into
    # `reconcile_winner_prose`, which repairs the `comparison` dict IN PLACE.
    # Nothing about the outcome changes: the composition below reads the same
    # fields off the same dict, so every downstream surface — overview.winner,
    # the BC `comparison` alias, `recommendation` — still ships one consistent
    # winner in a single pass. The move exists so the SSE `verdict` event can
    # call the SAME chokepoint before it emits, instead of shipping GPT's index
    # and then contradicting itself in the `complete` payload that follows.
    # The chokepoint also owns the WINNER_INDEX_MISMATCH warning, and it is
    # idempotent, so the warning still fires exactly once per request even
    # though the streaming path now calls it twice on the same dict.
    winner_index = reconcile_winner_prose(
        comparison, scoring_result, product_names, tradeoffs
    )
    win_margin = scoring_result.get("win_margin", 0)

    # S3 L3 v2 (e) — GPT-qualitative-winner as a GROUNDED CROSS-CHECK LOG ONLY.
    # The shipped winner is ALWAYS the genuine deterministic argmax (the GPT
    # verdict EXPLAINS it). When ENABLE_GPT_WINNER is ON and the GPT verdict's
    # GROUNDED independent winner DISAGREES with the deterministic winner, LOG it
    # (like WINNER_INDEX_MISMATCH) for S3.1 investigation — NO index override
    # (override creates the consistency trap the v2 pivot removed). Default OFF.
    if _gpt_winner_lever_enabled():
        indep = _grounded_gpt_winner(comparison)
        if indep is not None and indep != winner_index:
            logger.info(
                "GPT_WINNER_DISAGREES deterministic=%s gpt_independent=%s grounded=true basis=%r",
                winner_index, indep,
                (comparison.get("independent_winner_basis") or "")[:120],
            )

    # Build personalization metadata
    personalized = user_preferences is not None and bool(user_preferences)
    personalization_factors = []
    if personalized:
        for p in user_preferences.get("priorities", []):
            personalization_factors.append(f"priority_{p}")
        if user_preferences.get("budget"):
            personalization_factors.append(f"budget_{user_preferences['budget']}")
        for tag in user_preferences.get("lifestyle", []):
            personalization_factors.append(f"lifestyle_{tag}")

    # D08 (ENABLE_JSONLD_RATING): read ONCE per build. ON, no rating is derived
    # from the scores (an unknown rating stays unknown) and the reviews products
    # gain the additive `jsonld_rating` (the post-pass before the return). OFF:
    # the derive loop below runs exactly as before.
    _d08_rating_on = _jsonld_widen.jsonld_rating_enabled()

    # Derive ratings for products with no real ratings
    if not _d08_rating_on:
        for i, pd_item in enumerate(product_data):
            if pd_item.get("rating") is None:
                key = f"product_{i}"
                overall = scoring_result.get("scores", {}).get(key, {}).get("overall", MISSING_SCORE)
                pd_item["rating"] = derive_rating_from_scores(overall)
                pd_item["rating_derived"] = True

    # Bundle D Task 2.B.2 (A.7.2) — defense-in-depth: strip the `note`
    # field from price objects whose source_method is "estimated".
    # Frontend already silences "Estimated from training data" copy per
    # Bundle C `ca84eff`, but backend should not ship the string at all
    # when the source is Tier 3 GPT fallback. Keeps the source_method
    # enum value (consumed by analytics + admin dashboards) untouched —
    # only the user-rendered `note` text is removed.
    for pd_item in product_data:
        _price = pd_item.get("price")
        if isinstance(_price, dict) and _price.get("source_method") == "estimated":
            if "note" in _price:
                _price["note"] = None

    # Task C1 — price-pending presentation. A resolved price that is NOT
    # genuine/showable (estimated, fails an accuracy guard, or a
    # sample/decant listing) must NOT surface a misleading amount. Normalize
    # it to the price-pending shape so the FE (Phase 4) renders a "pricing in
    # a future update" line. This is the SINGLE chokepoint shared by both the
    # sync and streaming paths (build_comparison_response), so the rule is
    # applied consistently. Showable prices (genuine BHD + a real converted_usd)
    # pass through unchanged. Nulling the amount also makes _dim_price /
    # _dim_value (built below via _build_scoring_v2) take their honest
    # missing-data path, so no cross-price delta is asserted on a pending price.
    _guard_rejected_diag = []  # B7 — gate-rejection reasons go to METADATA, not price
    _region_guard_on = _prescoring_guard_on = False  # PCT-F3: bound before the try
    try:
        from app.services.price_service import (
            is_price_showable, make_pending_price, _infer_category_from_query,
            region_currency_guard_enabled,
            prescoring_showable_guard_enabled,
        )
        from app.services.exchange_rate_service import get_region_currency
        # M13-11 — the request region's own currency, resolved once. Empty/unknown
        # region defaults to BHD (get_region_currency's contract).
        _region_currency = get_region_currency(region).upper()
        _region_guard_on = region_currency_guard_enabled()
        _prescoring_guard_on = prescoring_showable_guard_enabled()
        for _pd_idx, pd_item in enumerate(product_data):
            _name = pd_item.get("full_name") or pd_item.get("name") or ""
            _price = pd_item.get("price")
            # Fall back to a query-inferred category when the product carries none,
            # so the backstop's variant-qualifier axis (FE/Pro/Max) still engages.
            _cat = pd_item.get("category") or _infer_category_from_query(_name)
            if not isinstance(_price, dict):
                # SIB-5/G1 — a raw None / non-dict price (supplements returned
                # NO price, a `_price_fallback_on_miss` terminal that surfaced a
                # bare None, or any non-dict slot) must render the calm pending
                # line, NOT the FE "N/A" branch (ResultsContent.tsx:128). This is
                # the response_builder backstop to WS-2's deliberate upstream None
                # (kept None so the INSUFFICIENT_DATA fake-winner guard works);
                # by the time we reach here the comparison is PROCEEDING, so
                # pending this None is correct.
                pd_item["price"] = make_pending_price(
                    currency="BHD", reason="pending_genuine",
                )
                pd_item["best_price"] = None
                if "retailer" in pd_item:
                    pd_item["retailer"] = None
                continue
            # M18 CD-interactions-02 — harvest the diagnostic that the PRE-SCORING
            # pass (price_service.apply_region_currency_guard) stashed on the
            # PRODUCT dict. That pass already pended the price, so the
            # `unavailable` early-continue just below would return before the
            # region_currency_mismatch diag is appended and metadata.guard_rejected
            # would silently lose it. Harvest FIRST, then let the continue run.
            # (Product-level `_`-prefixed key, never price-level: public_price_view
            # only strips `_`-keys from a price when ENABLE_EXACT_PRICE_GATE is ON.)
            if _region_guard_on and pd_item.get("_region_guard_rejected") == (
                "region_currency_mismatch"
            ):
                _entry = {"product_index": _pd_idx,
                          "reason": "region_currency_mismatch"}
                if _entry not in _guard_rejected_diag:
                    _guard_rejected_diag.append(_entry)
            # W4-3 (ENABLE_PRESCORING_SHOWABLE_GUARD, default OFF) — harvest the
            # reason the PRE-SCORING showable pass
            # (price_service.apply_prescoring_showable_guard) stashed on the
            # PRODUCT dict, for the same reason as the region harvest above: that
            # pass already pended the price, so the `unavailable` early-continue
            # just below would drop it and the canary would read clean. The
            # reason may be `not_showable` (an estimated / sample / low-floor row
            # the predicate rejects before stamping any guard_rejected). Flag OFF:
            # never harvested (byte-identical).
            if _prescoring_guard_on:
                _psr = pd_item.get("_prescoring_showable_rejected")
                if _psr:
                    _guard_rejected_diag.append(
                        {"product_index": _pd_idx, "reason": _psr}
                    )
            # An upstream pass (e.g. Task C2 size-basis reconciliation in the
            # orchestrator) may already have marked this price pending with its
            # OWN reason (size_mismatch). Don't clobber that reason — it's
            # already non-showable and correctly shaped.
            if _price.get("unavailable") is True:
                continue
            # M13-11 (ENABLE_REGION_CURRENCY_GUARD, default OFF) — pend a price
            # whose currency does not match the request region's currency (a BHD
            # adapter price served to a Saudi region). Every downstream consumer
            # reads price.amount as a bare number, so a mislabelled price wins or
            # loses the comparison as if it were the region currency. Flag OFF:
            # this block never runs (byte-identical).
            if _region_guard_on:
                _pcur = str(_price.get("currency") or "").upper()
                if _pcur and _pcur != _region_currency:
                    _price["guard_rejected"] = "region_currency_mismatch"
                    _guard_rejected_diag.append(
                        {"product_index": _pd_idx,
                         "reason": "region_currency_mismatch"}
                    )
                    pd_item["price"] = make_pending_price(
                        currency=_region_currency, reason="pending_genuine",
                        size=_price.get("size"),
                    )
                    pd_item["best_price"] = None
                    if "retailer" in pd_item:
                        pd_item["retailer"] = None
                    continue
            if not is_price_showable(_name, _price, _cat, enforce_correctness=True):
                _pend = make_pending_price(
                    currency=_price.get("currency") or "BHD",
                    reason="pending_genuine",
                    size=_price.get("size"),
                )
                # NO-FAB measurement (1J) — record the correctness-gate rejection
                # reason (out_of_stock / non_pdp_url / no_identity / not_exact) in
                # METADATA so the KPI/eval can MEASURE the gate's blast radius (B7:
                # NOT on the public price object). The pend stays clean; the FE
                # renders the generic "pricing lands soon" line (reason=pending_genuine).
                _gr = _price.get("guard_rejected")
                if _gr:
                    _gr_entry = {"product_index": _pd_idx, "reason": _gr}
                    # W4-3 (R3) — under ENABLE_PRESCORING_SHOWABLE_GUARD the harvest
                    # above may already carry this (product_index, reason) for a
                    # product whose price was not pended upstream; append once.
                    # Flag OFF: the unconditional append, byte-identical.
                    if not _prescoring_guard_on or _gr_entry not in _guard_rejected_diag:
                        _guard_rejected_diag.append(_gr_entry)
                pd_item["price"] = _pend
                # Keep best_price/currency/retailer mirrors honest.
                pd_item["best_price"] = None
                if "retailer" in pd_item:
                    pd_item["retailer"] = None
    except Exception:  # noqa: BLE001 — price-pending must never crash the response
        logger.warning("price-pending normalization skipped", exc_info=True)

    # INC-P2 PRICE-NOT-LOST - the wire copies (ENABLE_PRICE_NOT_LOST; None when OFF or
    # on any fault, so the body is the flag-OFF body) and the UNFLAGGED log-only
    # PRICE_OUTCOME line per product. product_data is never mutated here: every
    # consumer below keeps reading the projected prices (P2-4).
    _p2_wire = _p2_wire_prices(product_data, category_used, region)
    _p2_price_outcome(product_data, _p2_wire, _guard_rejected_diag)

    # W4-7 Part B (ENABLE_CONFIDENCE_SINGLE_COMPUTATION) — ONE confidence
    # computation, AFTER the chokepoint (it sees the price the user sees), with
    # the identity-matched listing counts (on COPIES) and the REAL cache hit;
    # emitted verbatim on overview.confidence AND scoring_v2. Flag OFF: None,
    # the caller's dict ships and scoring_v2 recomputes exactly as before.
    _single_conf = None
    if confidence_single_computation_enabled():
        try:
            # R25 — a None / absent count (no pool captured: a price-cache hit, a
            # partial) is UNKNOWN: that product goes in exactly as the flag-OFF
            # path passes it (today's evidence); a captured count (0 included) rides
            # the copy as shopping_count.
            _single_conf = compute_confidence(
                [{**p, "shopping_count": int(p["_shopping_listing_count"])}
                 if p.get("_shopping_listing_count") is not None else dict(p)
                 for p in product_data],
                cached=_compute_cache_observability(product_data)["cache_hit"],
            ) or {}
            # R4/R12 — never High/Medium beside ANY pending shown price (a raw
            # None price -- the chokepoint degraded -- is no shown price either).
            if any(p.get("price") is None
                   or (isinstance(p.get("price"), dict)
                       and (p["price"].get("unavailable") or p["price"].get("amount") is None))
                   for p in product_data):
                _legs = dict(_single_conf.get("legs") or {})
                if _legs.get("price") in ("strong", "acceptable"):
                    _legs["price"] = "weak"
                    _single_conf["legs"] = _legs
                    _strong = sum(1 for v in _legs.values() if v == "strong")
                    _single_conf["overall"] = (
                        "high" if _strong >= 3 else "medium" if _strong >= 2 else "low"
                    )
            confidence = _single_conf
        except Exception as exc:  # noqa: BLE001 — the builder must never raise
            # R20 — degrade to the flag-OFF path EXACTLY: overview ships the
            # caller's dict (already {} when None, above), nothing is threaded
            # and scoring_v2 recomputes on the SHOWN prices itself. One WARNING,
            # the exception TYPE only (never str(exc), never a traceback).
            logger.warning("[W4-7] single confidence computation failed: %s",
                           type(exc).__name__)
            _single_conf = None

    # Task A5 — fail-closed score-internals scrub at the SINGLE chokepoint.
    # Drop any pro/con whose text leaks an internal scoring artifact
    # ("Strong presentation score of 100.", "+18pt longevity", etc.). Mutating
    # the canonical pros_cons lists in place covers ALL downstream consumers
    # at once: overview.products[i].pros/cons (built below), the per-product
    # pros_cons block (_build_pros_cons_block reads the same dict), and the
    # legacy products[i] alias (flat pros/cons projected from pros_cons further
    # down). The winner-text scrub (reason/key_tradeoff/declaration/name) is
    # applied at the overview.winner emit + recommendation below.
    for pd_item in product_data:
        _pc = pd_item.get("pros_cons")
        if isinstance(_pc, dict):
            _pros = _pc.get("pros")
            if isinstance(_pros, list):
                _pc["pros"] = [p for p in _pros if not has_score_internals(p)]
            _cons = _pc.get("cons")
            if isinstance(_cons, list):
                _pc["cons"] = [c for c in _cons if not has_score_internals(c)]

    # SIB-4 (WS-5 / G5) — widen the fail-closed score-internals scrub to EVERY
    # user-visible GPT text field. The A5 scrub above only covers pros/cons +
    # (below) the winner text. These four `comparison` keys ALSO carry free GPT
    # text a user sees, and each surfaces on BOTH a dedicated slot (overview /
    # specs / personalization) AND the `result["comparison"]` BC alias. Mutating
    # the SOURCE `comparison` keys IN PLACE here — BEFORE the value_context
    # closure read (below) and the `result = {...}` assembly — is the single
    # chokepoint: every downstream read (the `_value_context_for` closure, the
    # `best_for` / `spec_advantages` emits, `personalized_insights` at both the
    # dedicated slot and the top-level alias, AND `result["comparison"]`) then
    # ships clean in one pass. STRIP one-sentence fields (value_context /
    # best_for / insight) — "" if fully leaked, the FE tolerates a blank. DROP
    # whole list elements for advantages/similar (pros/cons semantics: an
    # advantage that is purely a number is meaningless once the number is
    # removed). pros/cons are .pop()'d off `comparison` upstream → already safe.
    # W4-12 — the block MOVED into `scrub_verdict_prose` (shared with the SSE
    # `verdict` emit), which also writes the scrubbed winner text back; its
    # return value is the `metadata.verdict_scrubbed` telemetry (written below,
    # once `result` exists).
    _verdict_scrubbed = scrub_verdict_prose(comparison, product_names, winner_index)

    # Task C3 — fail-closed price-adjective drop (defense-in-depth beside C1/C2).
    # The price-pending normalization above runs FIRST, so a non-showable price
    # now carries price.unavailable=True (whether newly pended here or already
    # pended upstream with reason=size_mismatch and skipped). For such a product
    # ONLY, drop any pro/con asserting a price adjective ("premium price",
    # "affordable", "cheaper", "great value", ...) — that text would render
    # beside a "Pricing lands in a future update" card and read as a
    # contradiction. Mutating the canonical pros_cons lists in place covers
    # overview.products[i] + the _build_pros_cons_block mirror + the legacy
    # products[i] flat alias at once (same chokepoint as the A5 scrub). Showable
    # prices keep their price adjectives untouched.
    for pd_item in product_data:
        _price = pd_item.get("price")
        if not (isinstance(_price, dict) and _price.get("unavailable") is True):
            continue
        _pc = pd_item.get("pros_cons")
        if isinstance(_pc, dict):
            _pros = _pc.get("pros")
            if isinstance(_pros, list):
                _pc["pros"] = [p for p in _pros if not _leaks_price_adjective(p)]
            _cons = _pc.get("cons")
            if isinstance(_cons, list):
                _pc["cons"] = [c for c in _cons if not _leaks_price_adjective(c)]

    # W4-4 (FABLE RED-GATE ruling 1) — the honest-partial null and blanks are
    # SCOPED to partial responses; a non-partial build keeps today's behaviour.
    _w44_is_partial = isinstance(metadata, dict) and metadata.get("partial") is True
    # W4-12 (K12) — the margin flag is read ONCE per build, or routed in by scs.
    _margin_on = single_verdict_margin_enabled() if _single_margin is None else bool(_single_margin)

    # INC-RT1 RESULT-TRUTH (ENABLE_RESULT_TEXT_TRUTH; default OFF, read ONCE per build as the
    # FIRST statement of this path: OFF nothing below runs and the literal's scoring_v2 call
    # is today's). ON: the text plan on COPIES; then scoring_v2 WITH step 6 (it reads no
    # text field, so building it before the write equals building it after); the plan is
    # written only when both succeeded, so a fault on either ships the flag-OFF body with
    # ONE WARNING (the exception type only). The two locals above moved here unchanged.
    _rt_on = result_text_truth_enabled()
    _rt_text_plan = None
    _rt_scored = False
    _rt_scoring_v2 = None
    if _rt_on:
        try:
            _rt_text_plan = _rt_plan(product_data, comparison, _p2_wire, category_used)
        except Exception as _rt_exc:  # noqa: BLE001 -- the flag-OFF body ships instead
            logger.warning("RESULT_TRUTH skipped: %s", type(_rt_exc).__name__)
            _rt_text_plan = None
        if _rt_text_plan is not None:
            _rt_scoring_v2 = _build_scoring_v2(
                product_data, scoring_result, category_used, winner_index, honest_null=_w44_is_partial,
                single_margin=_margin_on, precomputed_confidence=_single_conf, _rt=_rt_text_plan["rt"],
            )
            _rt_scored = True
            if not _rt_text_plan["rt"].get("scoring_fault"):
                try:
                    if _rt_apply(_rt_text_plan, comparison, product_data):
                        _rt_counts = _rt_text_plan["counts"]
                        logger.info(
                            "RESULT_TRUTH price_claims=%d unidentified=%s size_claims=%d name_claims=%d wiped=%d",
                            _rt_counts["price"],
                            ",".join(str(i) for i in sorted(_rt_text_plan["rt"]["unidentified"])) or "none",
                            _rt_counts["size"], _rt_counts["name"], _rt_counts["wiped"],
                        )
                except Exception as _rt_exc:  # noqa: BLE001 -- the body never breaks on it
                    logger.warning("RESULT_TRUTH skipped: %s", type(_rt_exc).__name__)

    # Verdict text scrub — strip any score-leaking sentence from the winner
    # narrative and supply a qualitative fallback when scrubbing empties it.
    # This one source field (`winner_reason`) fans out to overview.winner.reason
    # AND the top-level recommendation, so scrubbing it once covers both
    # (plus Home/History/Share, which re-read this payload).
    _winner_name = product_names[winner_index] if product_names else ""
    _scrubbed_reason = strip_score_internals(
        comparison.get("winner_reason", "")
    ) or _QUALITATIVE_WINNER_REASON(_winner_name)
    _scrubbed_tradeoff = strip_score_internals(comparison.get("key_tradeoff", "")) or ""
    _scrubbed_declaration = strip_score_internals(comparison.get("winner_declaration", "")) or ""
    # overview.winner.name historically copies winner_declaration (falling back
    # to the product name); scrub it and fall back to the bare product name.
    _scrubbed_winner_name_field = (
        strip_score_internals(comparison.get("winner_declaration", "")) or _winner_name
    )
    # M21 #110 — the reconciliation that used to live HERE now runs at the
    # `reconcile_winner_prose` chokepoint above, which repairs the `comparison`
    # dict IN PLACE before this composition reads it. The four locals below
    # therefore already resolve to the reconciled values on a mismatch (the
    # declaration and key_tradeoff to "", the reason to the qualitative
    # fallback, and `_scrubbed_winner_name_field` to the deterministic product
    # name via the `or _winner_name` fallback). Re-applying it here would be a
    # double application of the same repair on the same fields.

    # Detect price method mismatch
    price_methods = [p.get("price", {}).get("source_method") for p in product_data if p.get("price")]
    unique_methods = set(m for m in price_methods if m)

    # value_context: per-product dict (preferred) with legacy-string fallback.
    # Bug fix: previously a single comparison-level string was fanned out to
    # every product slot, producing identical text on each product card.
    raw_value_context = comparison.get("value_context", "")
    if isinstance(raw_value_context, dict):
        def _value_context_for(idx: int) -> str:
            return raw_value_context.get(f"product_{idx}", "") or ""
    else:
        # Legacy comparison-level string — both products share it (old behaviour
        # preserved for fixtures and pre-prompt-update payloads).
        _legacy_vc = raw_value_context if isinstance(raw_value_context, str) else ""
        def _value_context_for(idx: int) -> str:  # noqa: E306 — single-purpose helper
            return _legacy_vc

    # B7 — strip internal diagnostics (guard_rejected + _-prefixed keys) from the
    # PUBLIC price projection. Returns a fresh dict, so the orchestrator's cache-hit
    # metadata that reads `_cached` off the pre-projection price is unaffected.
    from app.services.price_service import public_price_view

    result = {
        "success": True,
        "query": query,
        "category": category_used,
        "category_switched": category_switched,
        "original_category": original_category,

        "overview": {
            "winner": {
                "product_index": winner_index,
                # Task A5 — scrubbed verdict text (fail-closed; fallbacks above).
                "name": _scrubbed_winner_name_field,
                "declaration": _scrubbed_declaration,
                "reason": _scrubbed_reason,
                "key_tradeoff": _scrubbed_tradeoff,
                "margin": win_margin,
            },
            "products": [
                {
                    "brand": pd.get("brand"),
                    "name": pd.get("name"),
                    # Lane 1 L1.7 — short variant tag like '128GB · Black'.
                    # Empty string when no hooks fire (FE renders title alone).
                    "variant": _compose_variant_string(pd, category_used),
                    "price": (_p2_wire[i][0] if _p2_wire else public_price_view(pd.get("price"))),
                    # A5 — never surface a derived/estimated rating as authoritative
                    # (derive_rating_from_scores OR gpt_review_aggregate set
                    # rating_derived=True). Real review_count is preserved.
                    "rating": (None if pd.get("rating_derived") is True else pd.get("rating")),
                    "review_count": pd.get("review_count"),
                    "overall_score": scoring_result.get("scores", {}).get(f"product_{i}", {}).get("overall"),
                    "value_badge": pd.get("value_badge", "fair_price"),
                    "value_context": _value_context_for(i),
                    "pros": pd.get("pros_cons", {}).get("pros", []) if isinstance(pd.get("pros_cons"), dict) else [],
                    "cons": pd.get("pros_cons", {}).get("cons", []) if isinstance(pd.get("pros_cons"), dict) else [],
                    # Lane 1 L1.8 — explicit accordion block for design Screen 1.
                    # FE stars the winner side via `is_winner`. Kept additive
                    # alongside legacy `pros` / `cons` flat keys for one
                    # release; consumers can migrate at their own pace.
                    "pros_cons": _build_pros_cons_block(pd, is_winner=(i == winner_index)),
                    "best_for": comparison.get("best_for", {}).get(f"product_{i}", ""),
                    # Bundle E S3 — per-product image URL (Tier cascade
                    # resolved upstream in _fetch_product_data Phase 1).
                    # String when any tier hit; None when all tiers exhausted
                    # (frontend renders placeholder primitive).
                    "image_url": pd.get("image_url"),
                    # Bundle D A.6.4 — per-product budget-fit indicator.
                    # 'match' / 'near' / 'mismatch' / 'unknown'.
                    # price_tiers map is keyed by "{brand} {name}".strip()
                    # per scoring_service:price_tiers_map construction.
                    "value_match": _compute_value_match(
                        scoring_result.get("price_tiers", {}).get(
                            f"{pd.get('brand', '')} {pd.get('name', '')}".strip(),
                            "",
                        ),
                        (user_preferences or {}).get("budget"),
                    ),
                    # S3 L3 v2 — raw scoring inputs for the offline param sweep,
                    # emitted ONLY when EVAL_CAPTURE_DEBUG is set (the one capture
                    # run). None otherwise → key carries None in normal prod; FE
                    # ignores unknown keys. Kept additive + last so it never
                    # shifts the user-facing shape.
                    "_debug_capture": (
                        _debug_capture_payload(pd) if _eval_capture_debug_enabled() else None
                    ),
                }
                for i, pd in enumerate(product_data)
            ],
            "tradeoffs": tradeoffs,
            "confidence": confidence,
        },

        "specs": {
            "products": [
                {
                    "brand": pd.get("brand"),
                    "name": pd.get("name"),
                    "specs": pd.get("specs"),
                    "spec_advantages": comparison.get("specs_comparison", {}).get(f"product_{i}_advantages", []),
                }
                for i, pd in enumerate(product_data)
            ],
            # Lane 1 L1.9 — augment specs_comparison with `rows` list so
            # design Screen 4 can render the per-row table with emerald
            # winner highlighting. Existing `product_0_advantages`,
            # `product_1_advantages`, `similar` keys remain (additive).
            "specs_comparison": {
                **(comparison.get("specs_comparison") or {}),
                "rows": _build_specs_rows(product_data),
            },
        },

        "reviews": {
            "products": [
                {
                    "brand": pd.get("brand"),
                    "name": pd.get("name"),
                    # A5 — derived/estimated ratings (rating_derived=True) are
                    # nulled here too; real review_count is kept.
                    "rating": (None if pd.get("rating_derived") is True else pd.get("rating")),
                    "review_count": pd.get("review_count"),
                    "rating_source": pd.get("rating_source"),
                    # L2 per-race timeout sets pd['reviews']=None on TimeoutError;
                    # the legacy `.get("reviews", {})` returns None (not {}) when
                    # the key is PRESENT with None value, then .get('review_summary')
                    # raises AttributeError. (X or {}).get(...) coalesces None→{}.
                    # Regression: PYTHON-FASTAPI-J event ecaa64acab224c599c9aba3bb92dfc89.
                    # WS-5 follow-up — scrub any internal-score leak from the
                    # review_summary free GPT text (consensus + highlights[].point);
                    # REVIEWS_EXTRACTION_SYSTEM has no score-forbid rule and the
                    # payload is persisted/re-served even though the FE no longer
                    # renders it (Contract 2 → review_praise).
                    "review_summary": scrub_review_summary(
                        (pd.get("reviews") or {}).get("review_summary", {
                            "overall_sentiment": "mixed",
                            "consensus": "",
                            "highlights": [],
                            "review_volume": "minimal",
                            "agreement_level": "moderate",
                        })
                    ),
                    # ITEM 1 — up to 3 per-source review quotes the FE Reviews
                    # accordion renders as compact AMAZON ★★★★★ "quote" lines.
                    # Built in _fetch_product_data from REAL organic snippets
                    # (no fabricated ratings); [] when none could be attributed
                    # (FE falls back to highlights, then a calm empty line).
                    "retailer_quotes": (pd.get("reviews") or {}).get("retailer_quotes", []),
                    # Faithful-Results Phase 5 (Contract 2) — synthesized praise
                    # line (non-verbatim, no citations/domains), mirrored here for
                    # streaming/section parity (canonical home is products[i]).
                    # None when no positive signal — FE branches on presence and
                    # stops rendering retailer_quotes/highlights for this surface.
                    "review_praise": _safe_review_praise(pd),
                    # S3 L2 — cited YouTube review signal (flag-gated). None
                    # when ENABLE_YOUTUBE_SOURCE OFF / no signal. Frontend
                    # renders "~N views · top video by <channel>" as a cited
                    # review source; never the word "estimated", always cited.
                    "youtube_review_signal": _youtube_signal_for_response(pd),
                }
                for pd in product_data
            ],
        },

        "scoring": {
            "scores": scoring_result.get("scores", {}),
            "dimension_winners": scoring_result.get("dimension_winners", {}),
            "price_tiers": scoring_result.get("price_tiers", {}),
            "is_cross_tier": scoring_result.get("is_cross_tier", False),
            "scoring_method": scoring_result.get("scoring_method", "category_weighted"),
            "category_weights": scoring_result.get("category_weights", {}),
        },

        # INC-RT1: the ENABLE_RESULT_TEXT_TRUTH site built it first (with step 6); with the
        # switch OFF this is today's call, unchanged.
        "scoring_v2": _rt_scoring_v2 if _rt_scored else _build_scoring_v2(
            product_data, scoring_result, category_used, winner_index, honest_null=_w44_is_partial,
            single_margin=_margin_on, precomputed_confidence=_single_conf,
        ),

        "personalization": {
            "personalized": personalized,
            "factors": personalization_factors,
            "personalized_insights": comparison.get("personalized_insights", []),
            # Bundle C § 7b A.9.1 hot-fix — wire _compute_applied_shifts so
            # the personalization chip can read the qualitative direction
            # arrows. Empty list (NOT None) when no priorities set OR no
            # significant shifts — chip hides itself naturally.
            "applied_shifts": _safe_compute_applied_shifts(scoring_result),
        },

        "metadata": {
            "query": query,
            "region": region,
            "elapsed_ms": round(elapsed_seconds * 1000),
            "elapsed_seconds": round(elapsed_seconds, 2),
            "api_calls": api_calls,
            "total_cost": round(total_cost, 6),
            "gpt_calls": gpt_calls,
            "serper_calls": serper_calls,
            "cached": from_cache,
            "fact_check": {
                "product_0": (product_data[0].get("fact_check", {}) if len(product_data) > 0 else {}),
                "product_1": (product_data[1].get("fact_check", {}) if len(product_data) > 1 else {}),
            },
            "verdict_validation": verdict_validation,
            "timestamp": datetime.now().isoformat(),
            # Bundle C § 2e A.4.5 hot-fix — wire detect_comparison_quality so
            # the frontend can adapt verdict framing without a UI banner.
            # Returns 'normal' | 'weak' | 'weird' per spec § 2e triggers.
            "comparison_quality": _safe_detect_comparison_quality(product_data),
            # Bundle D A.6.5 — bundle-level flag for FE caption rendering.
            # True when the WINNER's price tier is two or more tiers off
            # the user's stated budget preference. False when user has no
            # budget set, winner tier unknown, or tiers align within ±1.
            "budget_mismatch": _compute_budget_mismatch(
                scoring_result.get("price_tiers", {}).get(
                    f"{product_data[winner_index].get('brand', '')} {product_data[winner_index].get('name', '')}".strip(),
                    "",
                ) if product_data and 0 <= winner_index < len(product_data) else "",
                (user_preferences or {}).get("budget"),
            ),
            # S2 I3.6 — missing-dimension coverage metric. Counts the
            # MISSING_SCORE cells across both products' per-dim breakdowns
            # (the genuine data gap BEFORE display omission). The KPI dial
            # for Ahmed's Decision B "no missing data / no false certainty";
            # the eval runner aggregates this per-run so the Tier-3 fill's
            # reduction is measured, not asserted.
            "missing_dim_cells": count_missing_dim_cells(
                scoring_result or {}, category_used
            ),
            # Faithful-Results Task 1.6 — per-response cache hit-rate signal:
            # cache_hit (any price from cache) + genuine_from_cache (a genuine-BH
            # price served from cache — the warmer-working dial). Spread so both
            # keys land directly on metadata.
            **_compute_cache_observability(product_data),
            # B7 — correctness-gate rejections (out_of_stock / non_pdp_url /
            # no_identity / not_exact) live in METADATA, never the public price. The
            # KPI/eval reads this for the gate's no-fab blast radius; the FE ignores it.
            "guard_rejected": _guard_rejected_diag,
        },
    }

    # Bundle D Task 2.B.1 (B.0) — merge caller-supplied `metadata` overrides
    # onto the auto-built metadata block. Caller wins on conflicting keys,
    # so a test or future analytics-injecting caller can override values
    # like `comparison_quality` directly without unpicking the full
    # positional spec. Same merge pattern as Pydantic model_dump-style
    # partial updates — keys not in the override are left untouched.
    # COST-METER (#66) -- the per-request OpenAI usage summary (model ids,
    # token counts, list-price USD; openai_pricing.summarize_openai_ledger),
    # additive and absent-unless-present (the model_downgraded precedent),
    # written BEFORE the override merge so a caller's metadata={"openai": ...}
    # wins. metadata.total_cost is untouched (it is NOT an OpenAI figure).
    if openai_usage is not None:
        result["metadata"]["openai"] = openai_usage
    # S81-03 (ENABLE_LLM_LEDGER_V2): the provider-neutral summary metadata.llm
    # beside metadata.openai (before the override merge, so a caller's
    # metadata={"llm": ...} wins), and the list price of every bound
    # OpenAI-ledger entry no tracked call claimed added to metadata.total_cost
    # (ruling R-S03-2). Each body falls back to the base value with ONE
    # WARNING naming the exception type only (R-S03-5).
    if _llm_pricing.llm_ledger_v2_enabled():
        if openai_usage is not None:
            try:
                _llm = _llm_pricing.build_llm_metadata(openai_usage)
                if _llm is not None:
                    result["metadata"]["llm"] = _llm
            except Exception as _exc:  # noqa: BLE001 -- telemetry never breaks a delivery
                logger.warning("[LLM-LEDGER] builder failed type=%s -- base value", type(_exc).__name__)
        try:
            _unclaimed = _llm_pricing.unclaimed_openai_cost_usd()
            if _unclaimed:
                result["metadata"]["total_cost"] = round(total_cost + _unclaimed, 6)
        except Exception as _exc:  # noqa: BLE001 -- telemetry never breaks a delivery
            logger.warning("[LLM-LEDGER] unclaimed failed type=%s -- base value", type(_exc).__name__)
    if metadata:
        result["metadata"].update(metadata)
    # W4-12 — scrub telemetry: present (True) only when the strip emptied the
    # reason on THIS call; absent otherwise (scs routes its own via `metadata`).
    if _verdict_scrubbed:
        result["metadata"]["verdict_scrubbed"] = True
    # W4-12 ENABLE_SINGLE_VERDICT_MARGIN — one margin: the overview carries the
    # scoring_v2 value, but only when there IS a second margin ({} / None keep
    # today's raw overview margin).
    if _margin_on and isinstance(result.get("scoring_v2"), dict) and result["scoring_v2"]:
        result["overview"]["winner"]["margin"] = result["scoring_v2"]["win_margin"]

    # Phase 3.1 — cohort proof line. Attach `cohort_summary` at the response
    # ROOT only when the orchestrator resolved a real cohort match AND the
    # shape is renderable (peer_count > 0, non-blank governorate). The
    # CohortBadge on ResultsScreen hides when peer_count <= 0 or !governorate,
    # so we OMIT the key entirely in those cases rather than ship a zero line.
    # Defensive re-validate here keeps a malformed orchestrator value from ever
    # reaching the FE; the orchestrator's _build_cohort_summary owns the
    # ENABLE_COHORT_PERSONALIZATION + match-quality gating.
    if isinstance(cohort_summary, dict):
        _peer_count = cohort_summary.get("peer_count")
        _gov = cohort_summary.get("governorate")
        if (
            isinstance(_peer_count, int)
            and not isinstance(_peer_count, bool)
            and _peer_count > 0
            and isinstance(_gov, str)
            and _gov.strip()
        ):
            result["cohort_summary"] = {
                "peer_count": _peer_count,
                "governorate": _gov,
            }

    # Backward compatibility aliases
    # Bundle C v1.1 § 1a defensive — the canonical v2 path
    # `overview.products[i].pros / .cons` is already flat (lines
    # 533-534 project from `pros_cons`). But this legacy alias ships
    # the RAW `product_data` list which has `pros_cons` NESTED only —
    # no flat `pros`/`cons` keys. qa's parser-ambiguity confusion this
    # session traced to a consumer reading `response.products[*].pros`
    # (legacy path) and getting undefined → 0. Project flat keys onto
    # each product_data dict in-place BEFORE alias assignment so both
    # paths agree. Idempotent — honors pre-set flat values; only
    # fills from `pros_cons` when the flat key is absent. Nested
    # `pros_cons` retained for any consumer that already reads it.
    for pd in product_data:
        if "pros" not in pd:
            pd["pros"] = (pd.get("pros_cons") or {}).get("pros") or []
        if "cons" not in pd:
            pd["cons"] = (pd.get("pros_cons") or {}).get("cons") or []
        # Bundle E S3 — ensure image_url is present (None when missing) so
        # FE consumers using the legacy `products` alias path don't see
        # KeyError; mirror the canonical `overview.products[*].image_url`.
        if "image_url" not in pd:
            pd["image_url"] = None
        # Faithful-Results Phase 5 (Contract 2) — synthesized review praise line
        # (non-verbatim, no citations, no domains) + a canonical real-only
        # rating_count. review_praise is None when there's no positive signal
        # (FE branches on presence). Built from the reviews the pipeline already
        # has — zero extra API calls; ratings never fabricated.
        pd["review_praise"] = _safe_review_praise(pd)
        # W4-12 — the alias re-shipped the RAW review_summary (the canonical
        # projection is scrubbed); ship the scrubbed copy in a NEW dict — the
        # caller's reviews object may be cache-owned. Placed after the praise
        # line (convention: both surfaces' praise derive from the same input).
        _rv = pd.get("reviews")
        if isinstance(_rv, dict) and isinstance(_rv.get("review_summary"), dict):
            pd["reviews"] = {**_rv, "review_summary": scrub_review_summary(_rv["review_summary"])}
        if "rating_count" not in pd:
            pd["rating_count"] = pd.get("review_count")
        # Faithful-Results Phase 3.2 (Contract 1) — category_profile: an ordered,
        # category-appropriate label/value list the FE renders from one generic
        # component (hidden when fields == []). Built from the product's specs +
        # CATEGORY_SPEC_SCHEMAS; canonicalizes its own category (keystone). Uses
        # the response-level category_used as the fallback when the per-product
        # category is missing, so BOTH products key the SAME schema (symmetry).
        pd["category_profile"] = _safe_category_profile(pd, category_used)
        # B7 — the legacy BC `products` alias ships the raw pd dicts; strip the
        # internal price diagnostics (guard_rejected + _-keys) here too, not just on
        # the overview projection. Safe to mutate now: the cache-hit metadata that
        # reads `_cached` was already computed when `result` was built above.
        if isinstance(pd.get("price"), dict):
            pd["price"] = public_price_view(pd["price"])
        # W4-7 Part B (R5) — the orchestrator's listing-count stash never
        # reaches the wire (unconditional: a no-op when absent).
        pd.pop("_shopping_listing_count", None)
        # SV0c: the size pend's private stash of the hidden listing (price_service
        # _mark_size_pending) never reaches the wire or the stored comparison
        # (unconditional: a no-op when absent).
        pd.pop("_size_pend_hidden", None)
    if _p2_wire:
        # INC-P2 (flag ON only): the pair marker, and the legacy alias as shallow
        # COPIES carrying the wire prices with every private _p2 key dropped, so
        # product_data keeps the projection for any later build (X1-R1).
        _p2_marker = _p2_pair_marker(product_data, category_used, _p2_wire)
        if _p2_marker is not None and isinstance(result.get("metadata"), dict):
            result["metadata"]["pair_price_sizes"] = _p2_marker
        result["products"] = _p2_alias_products(product_data, _p2_wire)
    else:
        # INC-P2 F1: a wire fault (or a flag flip after the reconcile) never ships a
        # private _p2 key; flag OFF carries none, so this is product_data itself.
        result["products"] = _p2_strip_private(product_data)
    # PCT-F3: the two OLDER private marks price_service stashes on the PRODUCT dict
    # (the pre-scoring showable guard's and the region guard's) never reach the legacy
    # alias, so never the stored history row either. The harvest above is their last
    # reader in this build. Each goes only under the switch that writes and harvests it
    # (both default OFF: the alias stays today's object). The harvest's try binds the two
    # switch locals from the switches once per build (both pre-bound to False just before
    # that try); this block reads the locals, never the switches, so a fault in that try
    # before the reads leaves both False and no mark goes, as today. New dicts, never
    # product_data: a later build on the same dicts (the hard-cap partial) still
    # harvests them.
    _f3_marks = tuple(k for k, on in (("_prescoring_showable_rejected", _prescoring_guard_on),
                                       ("_region_guard_rejected", _region_guard_on)) if on)
    if _f3_marks and any(isinstance(p, dict) and any(k in p for k in _f3_marks)
                         for p in result["products"] or []):
        result["products"] = [{k: v for k, v in p.items() if k not in _f3_marks}
                              if isinstance(p, dict) else p for p in result["products"]]
    # WS-A review-gate fix — the BC `comparison` alias ships in the payload and
    # carried the raw winner_reason/key_tradeoff/winner_declaration (a real leak
    # even though the FE renders the scrubbed overview/recommendation). Scrub the
    # alias too, fail-closed, reusing the locals computed above.
    comparison["winner_reason"] = _scrubbed_reason
    if "key_tradeoff" in comparison:
        comparison["key_tradeoff"] = _scrubbed_tradeoff
    if "winner_declaration" in comparison:
        comparison["winner_declaration"] = _scrubbed_declaration
    # Issue #99 — the BC alias shipped GPT's stale index while result["winner_index"]
    # (below) is the deterministic one; a client reading the alias saw the other
    # product win. One source of truth.
    comparison["winner_index"] = winner_index
    result["comparison"] = comparison
    # Task A5 — top-level recommendation reads the SCRUBBED winner reason
    # (same source field as overview.winner.reason), never the raw leak.
    result["recommendation"] = _scrubbed_reason
    # W4-4 R1(iii) — a partial whose scoring_v2 was nulled (only the
    # ENABLE_HONEST_PARTIAL_SCORING branch of _build_scoring_v2 returns None)
    # must not ship an unqualified input-order verdict: blank the reason, the
    # key_tradeoff, the recommendation alias and the persisted BC alias. Keys stay.
    if _w44_is_partial and result.get("scoring_v2") is None:
        result["overview"]["winner"]["reason"] = ""
        result["overview"]["winner"]["key_tradeoff"] = ""
        result["recommendation"] = ""
        comparison["winner_reason"] = ""
        if "key_tradeoff" in comparison:
            comparison["key_tradeoff"] = ""
    result["key_differences"] = []
    result["winner_index"] = winner_index
    result["category_used"] = category_used
    result["personalized"] = personalized
    result["personalization_factors"] = personalization_factors
    result["personalized_insights"] = comparison.get("personalized_insights", [])
    result["price_method_mismatch"] = len(unique_methods) > 1
    result["tier_context"] = {
        "price_tiers": scoring_result.get("price_tiers", {}),
        "is_cross_tier": scoring_result.get("is_cross_tier", False),
    }

    # B1 (S80, ENABLE_RESULT_STATUS_METADATA; default OFF, read per call -- the FIRST
    # statement of the predicate, so OFF reads no state): the honest machine-readable
    # status of this body (R-A4 vocabulary, R0-5 AUDITABLE reading), stamped after
    # every alias is in place and before the inference markers are stripped, so the
    # tier-3 field markers are still readable. Additive keys only: the crown
    # (winner_index, overview.winner.product_index, scoring_v2.overall_score,
    # comparison.winner_index) never moves here (B2 decides refusals). A failure
    # inside the stamp leaves the body exactly as with the flag OFF (2.12).
    if result_status_metadata_enabled():
        try:
            _b1 = assess_result(result, product_categories=product_categories)
            _b1_supported = _b1["status"] == STATUS_SUPPORTED
            _b1_cats = None
            if isinstance(product_categories, list) and len(product_categories) == 2:
                _b1_cats = [c if isinstance(c, str) else None for c in product_categories]
            _b1_md = result["metadata"]
            _b1_md["result_status"] = _b1["status"]
            _b1_md["identity_confidence"] = _b1["identity_confidence"]
            _b1_md["data_coverage"] = _b1["data_coverage"]
            _b1_md["data_coverage_literal"] = _b1["data_coverage_literal"]
            _b1_md["section_status"] = _b1["section_status"]
            if _b1_cats is not None:
                _b1_md["product_categories"] = _b1_cats
            result["overview"]["winner"]["supported"] = _b1_supported
            if not _b1_supported:
                # The first writer of metadata.winner_index (MYEZ-027): the History
                # list renders such a row with no winner highlight; Home skips it by
                # result_status, never by this key. Absent on a supported body.
                _b1_md["winner_index"] = None
        except Exception as _b1_exc:  # noqa: BLE001 -- the stamp never breaks a body
            logger.warning("[RESULT_STATUS] assess failed: %s", type(_b1_exc).__name__)
    # S81-20 (ENABLE_RESULT_GATE; default OFF, read per call -- the FIRST operand, so OFF
    # reads nothing more): the route-level gate re-assesses this body with the stamped
    # categories, so the per-product pair rides the body even with B1 OFF. setdefault:
    # under B1 the same value is already there. Additive key only; the crown never moves.
    if (result_gate_enabled() and isinstance(product_categories, list)
            and len(product_categories) == 2 and isinstance(result.get("metadata"), dict)):
        result["metadata"].setdefault(
            "product_categories", [c if isinstance(c, str) else None for c in product_categories])
    # S81-11b (ENABLE_RESULT_AGGREGATES; default OFF, read per call -- the FIRST statement,
    # so OFF never touches kb_views): the additive metadata.aggregates from the per-slot KB
    # views. A failure leaves the body exactly as with the flag OFF.
    if _kb_serve.result_aggregates_enabled():
        try:
            result["metadata"]["aggregates"] = _kb_serve.result_aggregates(kb_views)
        except Exception as _agg_exc:  # noqa: BLE001 -- the stamp never breaks a body
            logger.warning("[RESULT_AGGREGATES] stamp skipped: %s", type(_agg_exc).__name__)

    # D08 (ENABLE_JSONLD_RATING, the one read above): the additive channel-1
    # rating on reviews.products[i], only for a product that carries one; a
    # post-pass over the built list, so OFF the list is byte-identical.
    if _d08_rating_on:
        _d08_reviews = (result.get("reviews") or {}).get("products")
        if isinstance(_d08_reviews, list):
            for _d08_i, _d08_pd in enumerate(product_data):
                _d08_ch1 = _d08_pd.get("jsonld_rating") if isinstance(_d08_pd, dict) else None
                if (isinstance(_d08_ch1, dict) and _d08_ch1 and _d08_i < len(_d08_reviews)
                        and isinstance(_d08_reviews[_d08_i], dict)):
                    _d08_reviews[_d08_i]["jsonld_rating"] = dict(_d08_ch1)

    # S81-18b (ENABLE_STORE_LABEL; default OFF, read per call -- the FIRST statement, so OFF
    # never reads the label table): the additive price.store_label on products[i].price and
    # overview.products[i].price (new dicts; a price object is never mutated). A failure
    # leaves the body exactly as with the flag OFF.
    if _store_labels.store_label_enabled():
        try:
            _store_labels.label_prices(result, output_lang)
        except Exception as _sl_exc:  # noqa: BLE001 -- the pass never breaks a body
            logger.warning("[STORE_LABEL] pass skipped: %s", type(_sl_exc).__name__)

    # M18 CD-ci-truth-11 — final serialization walk: the internal
    # fabrication-provenance marker (inference_source="model_knowledge",
    # Tier 3 QA/dashboards only) must never ship to API clients. Applied at
    # the function's single exit so every projection (products alias,
    # overview, specs block, metadata) is covered. In-place, so all the
    # object identities established above are preserved.
    _strip_inference_markers(result)

    # INC-SZ1 (ENABLE_PRICED_SIZE_TRUTH; default OFF, read per call -- the FIRST statement, so
    # OFF never computes a plan): the priced bottle size on each SHOWN fragrance price and the
    # VOLUME value that agrees with it, written as new dicts and lists after the marker walk
    # (product_data is never written). A failure leaves the body exactly as with the switch OFF.
    from app.services import price_service as _sz_ps
    if _sz_ps.priced_size_truth_enabled():
        try:
            _sz_list = _sz_writes(result, _sz_plan(product_data, _p2_wire, category_used),
                                  product_data, category_used)
        except Exception as _sz_exc:  # noqa: BLE001 -- the pass never breaks a body
            _sz_list = []
            logger.warning("INC-SZ1 priced size pass skipped: %s", type(_sz_exc).__name__)
        for _sz_target, _sz_key, _sz_value in _sz_list:
            _sz_target[_sz_key] = _sz_value

    # PCT-F2 (ENABLE_SAVINGS_SIZE_TRUTH; default OFF, read per call -- the FIRST statement, so
    # OFF reads nothing else): the size basis of the stored legacy `products` pair, by INC-PCT1's
    # own rule, after every pass above (so it describes what History keeps). Only a pair of two
    # different known bottle sizes gets the additive metadata.price_size_basis; any other body
    # gets no key. The saved-history readers (home_routes, profile_routes) key on this stamp,
    # never on the switch. A failure leaves the body exactly as with the switch OFF.
    if savings_size_truth_enabled():
        try:
            _pf2_basis = _pf2_price_size_basis(result.get("products"), category_used)
            if _pf2_basis is not None and isinstance(result.get("metadata"), dict):
                result["metadata"]["price_size_basis"] = _pf2_basis
        except Exception as _pf2_exc:  # noqa: BLE001 -- the stamp never breaks a body
            logger.warning("[SAVINGS_SIZE] stamp skipped: %s", type(_pf2_exc).__name__)

    return result


# --------------------------------------------------------------------------- PCT-F2
# SAVINGS-SIZE-TRUTH (ENABLE_SAVINGS_SIZE_TRUTH, default OFF, read per call). With the switch OFF
# the stamp above reads nothing else; price_service and the INC-PCT1 rule are imported lazily,
# only with the switch ON.
def savings_size_truth_enabled() -> bool:
    """PCT-F2: ENABLE_SAVINGS_SIZE_TRUTH, read per call (the house idiom)."""
    return os.getenv("ENABLE_SAVINGS_SIZE_TRUTH", "false").strip().lower() in ("true", "1", "yes", "on")


def _pf2_price_size_basis(products: Any, category_used: Any) -> Optional[Dict[str, Any]]:
    """PCT-F2: {"mode": "per_ml", "sizes_ml": [a, b]} (slot order) when the stored pair holds two
    different known bottle sizes by INC-PCT1's rule (scoring_service.pair_price_basis: the
    canonical category fragrances as INC-P2 reads it, one currency, each size from the price's
    own size_ml, else its listing's one strict ml token); else None."""
    from app.services import price_service as _ps
    from app.services.scoring_service import pair_price_basis

    if not isinstance(products, list) or len(products) != 2:
        return None
    category = "fragrances" if _ps._p2_is_fragrance(category_used) else category_used
    basis = pair_price_basis(products, category)
    if basis.get("mode") != "per_ml":
        return None
    return {"mode": "per_ml", "sizes_ml": list(basis["sizes_ml"])}
