"""
Scoring Service - Deterministic, explainable product scoring from structured data.

Pure Python, ZERO API calls. Computes per-product scores from extracted specs,
prices, reviews, and user preferences. Same input = same output (deterministic).
"""
import logging
import os
import re
from typing import Dict, Any, List, Optional, Tuple

from app.services.extraction_service import CATEGORY_SPEC_SCHEMAS, canonicalize_category

logger = logging.getLogger(__name__)

# S2 I2.4 — spec schema fields that are EXTRACTION/verdict-awareness signals
# only and must NEVER enter deterministic scoring (design §4 hard rule: no new
# scoring dimension). `_score_specs` strips these from the schema field list so
# the coverage denominator and the per-field tally stay byte-identical to the
# pre-S2 behaviour. `heat_stability` (H8 Gulf-climate signal) is the first such
# key; the verdict prompt references it via the per-category H8 anti-pattern.
NON_SCORING_SPEC_KEYS = frozenset({"heat_stability"})

# Category-specific scoring dimensions (each category has 6)
CATEGORY_DIMENSIONS = {
    "electronics": [
        "performance_score", "value_score", "build_quality_score",
        "feature_score", "ecosystem_score", "futureproof_score",
    ],
    "grocery": [
        "nutrition_score", "ingredient_score", "taste_score",
        "serving_value_score", "dietary_score", "availability_score",
    ],
    "supplements": [
        "efficacy_score", "safety_score", "dosage_score",
        "serving_value_score", "form_score", "trust_score",
    ],
    "makeup": [
        "shade_score", "longevity_score", "skin_compat_score",
        "finish_score", "ingredient_safety_score", "perf_value_score",
    ],
    "skincare": [
        "actives_score", "evidence_score", "skin_compat_score",
        "formulation_score", "sensory_score", "results_value_score",
    ],
    "haircare": [
        "hair_match_score", "results_score", "ingredient_score",
        "scent_score", "multi_value_score", "scalp_score",
    ],
    "fragrances": [
        "character_score", "longevity_score", "projection_score",
        "versatility_score", "wear_value_score", "presentation_score",
    ],
    "fashion": [
        "craft_score", "fit_score", "style_score",
        "durability_score", "heritage_score", "cpw_score",
    ],
    "other": [
        "function_score", "build_score", "review_score",
        "value_score", "reliability_score", "feature_match_score",
    ],
}

# Weights per category (each sums to 1.0)
CATEGORY_DIMENSION_WEIGHTS = {
    "electronics":  {"performance_score": 0.25, "value_score": 0.20, "build_quality_score": 0.15, "feature_score": 0.20, "ecosystem_score": 0.10, "futureproof_score": 0.10},
    "grocery":      {"nutrition_score": 0.25, "ingredient_score": 0.20, "taste_score": 0.20, "serving_value_score": 0.15, "dietary_score": 0.15, "availability_score": 0.05},
    "supplements":  {"efficacy_score": 0.30, "safety_score": 0.25, "dosage_score": 0.15, "serving_value_score": 0.10, "form_score": 0.10, "trust_score": 0.10},
    "makeup":       {"shade_score": 0.20, "longevity_score": 0.25, "skin_compat_score": 0.20, "finish_score": 0.15, "ingredient_safety_score": 0.10, "perf_value_score": 0.10},
    "skincare":     {"actives_score": 0.25, "evidence_score": 0.20, "skin_compat_score": 0.20, "formulation_score": 0.15, "sensory_score": 0.10, "results_value_score": 0.10},
    "haircare":     {"hair_match_score": 0.25, "results_score": 0.25, "ingredient_score": 0.15, "scent_score": 0.15, "multi_value_score": 0.10, "scalp_score": 0.10},
    "fragrances":   {"character_score": 0.25, "longevity_score": 0.25, "projection_score": 0.15, "versatility_score": 0.15, "wear_value_score": 0.10, "presentation_score": 0.10},
    "fashion":      {"craft_score": 0.25, "fit_score": 0.20, "style_score": 0.20, "durability_score": 0.15, "heritage_score": 0.10, "cpw_score": 0.10},
    "other":        {"function_score": 0.25, "build_score": 0.15, "review_score": 0.25, "value_score": 0.15, "reliability_score": 0.10, "feature_match_score": 0.10},
}

# Backward compatibility alias — existing code imports CATEGORY_WEIGHTS
CATEGORY_WEIGHTS = CATEGORY_DIMENSION_WEIGHTS

# Per-category priority adjustments (8 priorities x 9 categories)
CATEGORY_PRIORITY_ADJUSTMENTS = {
    "electronics": {
        "price": {"value_score": 0.15, "performance_score": -0.10},
        "quality": {"performance_score": 0.10, "build_quality_score": 0.10, "value_score": -0.10},
        "brand_reputation": {"ecosystem_score": 0.10, "futureproof_score": 0.05, "value_score": -0.10},
        "durability": {"build_quality_score": 0.15, "futureproof_score": 0.05, "performance_score": -0.10},
        "latest_features": {"feature_score": 0.10, "futureproof_score": 0.10, "value_score": -0.10},
        "ease_of_use": {"ecosystem_score": 0.10, "feature_score": 0.05, "futureproof_score": -0.10},
        "eco_friendly": {"build_quality_score": 0.05, "ecosystem_score": 0.05, "performance_score": -0.05},
        "health_safety": {"build_quality_score": 0.10, "value_score": -0.05},
    },
    "grocery": {
        "price": {"serving_value_score": 0.15, "nutrition_score": -0.10},
        "quality": {"nutrition_score": 0.10, "ingredient_score": 0.10, "serving_value_score": -0.10},
        "brand_reputation": {"taste_score": 0.10, "availability_score": 0.05, "serving_value_score": -0.10},
        "durability": {"ingredient_score": 0.05, "dietary_score": 0.05, "taste_score": -0.05},
        "latest_features": {"nutrition_score": 0.05, "ingredient_score": 0.05, "availability_score": -0.05},
        "ease_of_use": {"availability_score": 0.10, "taste_score": 0.05, "ingredient_score": -0.10},
        "eco_friendly": {"ingredient_score": 0.10, "dietary_score": 0.05, "serving_value_score": -0.10},
        "health_safety": {"nutrition_score": 0.10, "dietary_score": 0.10, "taste_score": -0.10},
    },
    "supplements": {
        "price": {"serving_value_score": 0.15, "efficacy_score": -0.10},
        "quality": {"efficacy_score": 0.10, "dosage_score": 0.10, "serving_value_score": -0.10},
        "brand_reputation": {"trust_score": 0.10, "safety_score": 0.05, "serving_value_score": -0.10},
        "durability": {"safety_score": 0.10, "trust_score": 0.05, "form_score": -0.10},
        "latest_features": {"efficacy_score": 0.10, "dosage_score": 0.05, "form_score": -0.10},
        "ease_of_use": {"form_score": 0.15, "dosage_score": -0.10},
        "eco_friendly": {"safety_score": 0.05, "trust_score": 0.05, "serving_value_score": -0.05},
        "health_safety": {"safety_score": 0.10, "efficacy_score": 0.05, "serving_value_score": -0.10},
    },
    "makeup": {
        "price": {"perf_value_score": 0.15, "shade_score": -0.10},
        "quality": {"longevity_score": 0.10, "finish_score": 0.10, "perf_value_score": -0.10},
        "brand_reputation": {"finish_score": 0.10, "shade_score": 0.05, "perf_value_score": -0.10},
        "durability": {"longevity_score": 0.15, "ingredient_safety_score": 0.05, "shade_score": -0.10},
        "latest_features": {"shade_score": 0.10, "finish_score": 0.05, "perf_value_score": -0.10},
        "ease_of_use": {"finish_score": 0.10, "skin_compat_score": 0.05, "shade_score": -0.10},
        "eco_friendly": {"ingredient_safety_score": 0.10, "skin_compat_score": 0.05, "perf_value_score": -0.10},
        "health_safety": {"ingredient_safety_score": 0.10, "skin_compat_score": 0.10, "longevity_score": -0.10},
    },
    "skincare": {
        "price": {"results_value_score": 0.15, "actives_score": -0.10},
        "quality": {"actives_score": 0.10, "formulation_score": 0.10, "results_value_score": -0.10},
        "brand_reputation": {"evidence_score": 0.10, "formulation_score": 0.05, "results_value_score": -0.10},
        "durability": {"formulation_score": 0.10, "actives_score": 0.05, "sensory_score": -0.10},
        "latest_features": {"actives_score": 0.10, "evidence_score": 0.05, "sensory_score": -0.10},
        "ease_of_use": {"sensory_score": 0.10, "formulation_score": 0.05, "actives_score": -0.10},
        "eco_friendly": {"formulation_score": 0.10, "skin_compat_score": 0.05, "results_value_score": -0.10},
        "health_safety": {"skin_compat_score": 0.10, "formulation_score": 0.10, "sensory_score": -0.10},
    },
    "haircare": {
        "price": {"multi_value_score": 0.15, "hair_match_score": -0.10},
        "quality": {"results_score": 0.10, "ingredient_score": 0.10, "multi_value_score": -0.10},
        "brand_reputation": {"results_score": 0.10, "scent_score": 0.05, "multi_value_score": -0.10},
        "durability": {"ingredient_score": 0.10, "scalp_score": 0.05, "scent_score": -0.10},
        "latest_features": {"ingredient_score": 0.10, "results_score": 0.05, "multi_value_score": -0.10},
        "ease_of_use": {"scent_score": 0.10, "multi_value_score": 0.05, "ingredient_score": -0.10},
        "eco_friendly": {"ingredient_score": 0.10, "scalp_score": 0.05, "multi_value_score": -0.10},
        "health_safety": {"scalp_score": 0.10, "ingredient_score": 0.10, "scent_score": -0.10},
    },
    "fragrances": {
        "price": {"wear_value_score": 0.15, "character_score": -0.10},
        "quality": {"character_score": 0.10, "longevity_score": 0.10, "wear_value_score": -0.10},
        "brand_reputation": {"presentation_score": 0.10, "character_score": 0.05, "wear_value_score": -0.10},
        "durability": {"longevity_score": 0.15, "projection_score": 0.05, "presentation_score": -0.10},
        "latest_features": {"character_score": 0.10, "versatility_score": 0.05, "presentation_score": -0.10},
        "ease_of_use": {"versatility_score": 0.10, "projection_score": 0.05, "character_score": -0.10},
        "eco_friendly": {"character_score": 0.05, "presentation_score": 0.05, "wear_value_score": -0.05},
        "health_safety": {"character_score": 0.05, "versatility_score": 0.05, "wear_value_score": -0.05},
    },
    "fashion": {
        "price": {"cpw_score": 0.15, "craft_score": -0.10},
        "quality": {"craft_score": 0.10, "durability_score": 0.10, "cpw_score": -0.10},
        "brand_reputation": {"heritage_score": 0.10, "craft_score": 0.05, "cpw_score": -0.10},
        "durability": {"durability_score": 0.15, "craft_score": 0.05, "style_score": -0.10},
        "latest_features": {"style_score": 0.10, "fit_score": 0.05, "heritage_score": -0.10},
        "ease_of_use": {"fit_score": 0.10, "style_score": 0.05, "heritage_score": -0.10},
        "eco_friendly": {"craft_score": 0.05, "durability_score": 0.05, "cpw_score": -0.05},
        "health_safety": {"fit_score": 0.10, "durability_score": 0.05, "style_score": -0.10},
    },
    "other": {
        "price": {"value_score": 0.15, "function_score": -0.10},
        "quality": {"function_score": 0.10, "build_score": 0.10, "value_score": -0.10},
        "brand_reputation": {"reliability_score": 0.10, "review_score": 0.05, "value_score": -0.10},
        "durability": {"build_score": 0.10, "reliability_score": 0.10, "feature_match_score": -0.10},
        "latest_features": {"feature_match_score": 0.10, "function_score": 0.05, "value_score": -0.10},
        "ease_of_use": {"review_score": 0.10, "feature_match_score": 0.05, "build_score": -0.10},
        "eco_friendly": {"reliability_score": 0.05, "review_score": 0.05, "value_score": -0.05},
        "health_safety": {"reliability_score": 0.10, "build_score": 0.05, "value_score": -0.10},
    },
}

# Budget adjustments per category (same keys as category dimension weights).
# Bundle C § 3b: extend each category with `luxury` (mirrors the premium
# shape — same dims, same magnitudes) and `top_tier` (= luxury with the
# headline spec dim boosted by an extra +0.05). This keeps personalization
# behavior continuous across tier boundaries while honoring the spec's
# "top_tier expects more from the headline dimension" intent.
CATEGORY_BUDGET_ADJUSTMENTS = {
    "electronics": {
        "budget":   {"value_score": 0.10, "performance_score": -0.05},
        "mid":      {},
        "premium":  {"performance_score": 0.10, "value_score": -0.05},
        "luxury":   {"performance_score": 0.10, "value_score": -0.05},
        "top_tier": {"performance_score": 0.15, "value_score": -0.05},
    },
    "grocery": {
        "budget":   {"serving_value_score": 0.10, "nutrition_score": -0.05},
        "mid":      {},
        "premium":  {"nutrition_score": 0.10, "serving_value_score": -0.05},
        "luxury":   {"nutrition_score": 0.10, "serving_value_score": -0.05},
        "top_tier": {"nutrition_score": 0.15, "serving_value_score": -0.05},
    },
    "supplements": {
        "budget":   {"serving_value_score": 0.10, "efficacy_score": -0.05},
        "mid":      {},
        "premium":  {"efficacy_score": 0.10, "serving_value_score": -0.05},
        "luxury":   {"efficacy_score": 0.10, "serving_value_score": -0.05},
        "top_tier": {"efficacy_score": 0.15, "serving_value_score": -0.05},
    },
    "makeup": {
        "budget":   {"perf_value_score": 0.10, "shade_score": -0.05},
        "mid":      {},
        "premium":  {"longevity_score": 0.10, "perf_value_score": -0.05},
        "luxury":   {"longevity_score": 0.10, "perf_value_score": -0.05},
        "top_tier": {"longevity_score": 0.15, "perf_value_score": -0.05},
    },
    "skincare": {
        "budget":   {"results_value_score": 0.10, "actives_score": -0.05},
        "mid":      {},
        "premium":  {"actives_score": 0.10, "results_value_score": -0.05},
        "luxury":   {"actives_score": 0.10, "results_value_score": -0.05},
        "top_tier": {"actives_score": 0.15, "results_value_score": -0.05},
    },
    "haircare": {
        "budget":   {"multi_value_score": 0.10, "results_score": -0.05},
        "mid":      {},
        "premium":  {"results_score": 0.10, "multi_value_score": -0.05},
        "luxury":   {"results_score": 0.10, "multi_value_score": -0.05},
        "top_tier": {"results_score": 0.15, "multi_value_score": -0.05},
    },
    "fragrances": {
        "budget":   {"wear_value_score": 0.10, "character_score": -0.05},
        "mid":      {},
        "premium":  {"character_score": 0.10, "wear_value_score": -0.05},
        "luxury":   {"character_score": 0.10, "wear_value_score": -0.05},
        "top_tier": {"character_score": 0.15, "wear_value_score": -0.05},
    },
    "fashion": {
        "budget":   {"cpw_score": 0.10, "craft_score": -0.05},
        "mid":      {},
        "premium":  {"craft_score": 0.10, "cpw_score": -0.05},
        "luxury":   {"craft_score": 0.10, "cpw_score": -0.05},
        "top_tier": {"craft_score": 0.15, "cpw_score": -0.05},
    },
    "other": {
        "budget":   {"value_score": 0.10, "function_score": -0.05},
        "mid":      {},
        "premium":  {"function_score": 0.10, "value_score": -0.05},
        "luxury":   {"function_score": 0.10, "value_score": -0.05},
        "top_tier": {"function_score": 0.15, "value_score": -0.05},
    },
}

# Legacy aliases for backward compatibility
PRIORITY_ADJUSTMENTS = CATEGORY_PRIORITY_ADJUSTMENTS.get("other", {})
BUDGET_ADJUSTMENTS = {
    "budget": CATEGORY_BUDGET_ADJUSTMENTS["other"]["budget"],
    "mid": CATEGORY_BUDGET_ADJUSTMENTS["other"]["mid"],
    "premium": CATEGORY_BUDGET_ADJUSTMENTS["other"]["premium"],
}

# Maximum allowed shift ratio from category weight (±30%)
MAX_WEIGHT_SHIFT_RATIO = 0.30

# Behavioral and session weight shift caps
MAX_BEHAVIORAL_SHIFT_RATIO = 0.10  # ±10% of category weight
MAX_SESSION_SHIFT_RATIO = 0.05     # ±5% of category weight

# Spec fields higher/lower-is-better — organized by category
HIGHER_IS_BETTER_BY_CATEGORY = {
    "electronics": {"ram", "storage", "battery", "rear_camera", "front_camera"},
    "grocery": {"nutrition_protein", "shelf_life"},
    "supplements": {"count", "dosage", "serving_size"},
    "makeup": {"shade_range", "spf", "volume"},
    "skincare": {"spf", "volume"},
    "haircare": {"volume"},
    "fragrances": {"longevity", "volume"},
    "fashion": set(),
    "other": set(),
}

LOWER_IS_BETTER_BY_CATEGORY = {
    "electronics": {"weight"},
    "grocery": {"nutrition_calories", "nutrition_fat", "nutrition_carbs"},
    "supplements": {"nutrition_calories"},
    "makeup": set(),
    "skincare": set(),
    "haircare": set(),
    "fragrances": set(),
    "fashion": set(),
    "other": set(),
}

# Legacy flat sets for backward compatibility
HIGHER_IS_BETTER = set()
for _s in HIGHER_IS_BETTER_BY_CATEGORY.values():
    HIGHER_IS_BETTER |= _s
LOWER_IS_BETTER = set()
for _s in LOWER_IS_BETTER_BY_CATEGORY.values():
    LOWER_IS_BETTER |= _s

# Default score for missing data (legacy injection — flag-gated off by
# Bundle C § 2a. Kept as a constant for legacy `breakdown` consumers per
# the test_missing_score_constant_retained_for_legacy_path invariant.)
MISSING_SCORE = 50


# S3 winner-mechanism Option A1 — normalization dampening (team-lead APPROVED as
# DEFAULT, 2026-06-13). `_normalize_dimension` previously mapped the relative
# position with `30 + ratio*70` (range 30–100), so the product with even a
# SLIGHTLY higher raw spec number got 100 and the other got 30 — a 70pt swing
# manufactured from noise (the corpus-pinned driver of the 47%-wrong-on-clean
# winner gap). A1 narrows the spread to `45 + ratio*40` (range 45–85), and the
# genuine-tie return to the new band midpoint (65). This compresses BOTH the
# user-visible dim bars AND the winner/overall contribution (the FULL version).
# `DISABLE_DIM_NORM_DAMPENING` (default OFF) is the escape hatch: reverts to the
# legacy 30–100 spread + 70 tie if Ahmed wants the dramatic bars kept.
_DIM_NORM_FLOOR_DAMPENED = 45.0
_DIM_NORM_SPAN_DAMPENED = 40.0
_DIM_NORM_TIE_DAMPENED = 65.0
_DIM_NORM_FLOOR_LEGACY = 30.0
_DIM_NORM_SPAN_LEGACY = 70.0
_DIM_NORM_TIE_LEGACY = 70.0


def _signal_missing_for(raw: Dict[str, Any], signal: str) -> bool:
    """S3 L3 v2 [gate finding B] — is a dimension's SOURCE SIGNAL missing for this
    product, read from the per-signal `_<sig>_missing` flags (the source of truth),
    NEVER `== MISSING_SCORE` value-equality (a computed 50 is a real score).

    Signal → raw-flag mapping (mirrors _DIMENSION_SIGNAL_MAP + _compute_raw_scores):
      spec / review / reliability / popularity → `_<signal>_missing`
      value           → spec OR price missing (the value dim needs both)
      spec_secondary  → spec AND review both missing (blends the two; present if
                        either side has signal — matches the spec_secondary
                        fallback in _normalize_scores).
    """
    if signal == "value":
        return bool(raw.get("_spec_missing")) or bool(raw.get("_price_missing"))
    if signal == "spec_secondary":
        return bool(raw.get("_spec_missing")) and bool(raw.get("_review_missing"))
    return bool(raw.get(f"_{signal}_missing"))


def _dim_norm_dampening_disabled() -> bool:
    """Escape hatch reader — when ENV DISABLE_DIM_NORM_DAMPENING is set, revert
    `_normalize_dimension` to the legacy 30–100 spread (+ legacy 70 tie + NO
    magnitude-awareness — full legacy behavior). Read live (not cached) so a
    monkeypatch test + a Railway flip take effect without a restart."""
    import os
    return os.environ.get("DISABLE_DIM_NORM_DAMPENING", "").strip().lower() in (
        "1", "true", "yes", "on",
    )


# S3 L3 v2 — MAGNITUDE-AWARENESS (team-lead root-cause fix). _normalize_dimension
# mapped DIRECTION to the full band and ignored MAGNITUDE: relative min/max on a
# 2-product pair gave the higher value the ceiling + the lower the floor by ANY
# margin, so a +0.02% product got a decisive lead. The relative-gap tolerance
# makes the dim reflect the SIZE of the gap: gaps within the tolerance read as a
# ~tie (band midpoint); beyond it the lead opens scaled by the EXCESS gap
# ((gap−tol)/(1−tol)), smoothly (no cliff at the tolerance). Sweep-tunable via
# WINNER_DIM_GAP_TOLERANCE (deterministic post-data → offline-sweepable).
_DEFAULT_DIM_GAP_TOLERANCE = 0.08  # 8% relative gap ≈ tie


def _dim_gap_tolerance() -> float:
    import os
    raw = os.environ.get("WINNER_DIM_GAP_TOLERANCE")
    if raw is None:
        return _DEFAULT_DIM_GAP_TOLERANCE
    try:
        v = float(raw)
        return min(0.95, max(0.0, v))
    except (TypeError, ValueError):
        return _DEFAULT_DIM_GAP_TOLERANCE


def _magnitude_aware_ratio(current: float, lo: float, hi: float, higher_better: bool) -> float:
    """Return the 0..1 position of `current` between lo/hi AFTER applying the
    relative-gap tolerance: when the relative gap |hi−lo|/hi is within the
    tolerance, BOTH map to 0.5 (a tie at the band midpoint); beyond it, the
    effective ratio is scaled by how far past the tolerance the gap reaches so a
    small-but-real gap barely opens and a large gap opens fully. hi > lo assumed
    (caller handles hi==lo). Direction handled by `higher_better`."""
    span = hi - lo
    if span <= 0:
        return 0.5
    # S3 L3 v2 [gate finding C] — the relative-gap scale is the LARGER-magnitude
    # endpoint, max(|hi|, |lo|), NOT |hi|. With negative values |hi| can be the
    # SMALLER magnitude (e.g. lo=-100, hi=-10 → |hi|=10 ≪ |lo|=100), so dividing
    # by |hi| under-reported the scale and INFLATED rel_gap → a modest gap read
    # as decisive (the very noise→decisive failure A1 set out to kill). max(|.|)
    # is sign-agnostic and never smaller than |hi|, so positive-only pairs are
    # unchanged (hi is already the larger |.| there). Falls back to span only if
    # both endpoints are exactly 0 (span would be 0 → already returned above).
    denom = max(abs(hi), abs(lo))
    rel_gap = span / denom if denom > 0 else 1.0
    tol = _dim_gap_tolerance()
    if rel_gap <= tol:
        return 0.5  # within tolerance → genuine tie at the band midpoint
    # Excess factor in (0, 1]: how decisively the gap exceeds the tolerance.
    excess = (rel_gap - tol) / (1.0 - tol) if tol < 1.0 else 1.0
    excess = min(1.0, max(0.0, excess))
    # Position of `current` within [lo, hi] (0 at lo, 1 at hi).
    pos = (current - lo) / span
    if not higher_better:
        pos = 1.0 - pos
    # Pull `pos` toward the 0.5 midpoint by (1 - excess): a marginal gap keeps
    # both near 0.5; a decisive gap lets pos reach its extreme.
    return 0.5 + (pos - 0.5) * excess


# Bundle C § 2a flag — when ON, missing signals propagate as None instead
# of being injected with MISSING_SCORE=50. Cached at process init,
# mirroring _DEBUG_STAGE_TIMINGS pattern in structured_comparison_service.
# Tests reset via monkeypatch on _BUNDLE_C_SCORING_FLAG.
_BUNDLE_C_SCORING_FLAG = None


def _bundle_c_scoring_enabled() -> bool:
    global _BUNDLE_C_SCORING_FLAG
    if _BUNDLE_C_SCORING_FLAG is None:
        import os
        _BUNDLE_C_SCORING_FLAG = (
            os.environ.get("ENABLE_BUNDLE_C_SCORING", "false").lower()
            in {"1", "true", "yes"}
        )
    return _BUNDLE_C_SCORING_FLAG


# M20 #102 — ENABLE_CATEGORY_VALUE_BADGE (default OFF). When ON, `value_badge`
# reads the value-signal dimension the product's CATEGORY actually emits (7 of
# 9 categories do NOT emit `value_score`, so the badge was a constant
# `fair_price` for them) and resolves the price tier by product INDEX instead
# of by a bare name that never matched the brand+name tier map.
# Read LIVE (not process-cached like _bundle_c_scoring_enabled) so a Railway
# flip takes effect without a restart — 7 of 9 categories move from a constant
# to a varying badge in one step. Mirrors response_builder._gpt_winner_lever_enabled.
def _category_value_badge_enabled() -> bool:
    import os
    return os.environ.get("ENABLE_CATEGORY_VALUE_BADGE", "").strip().lower() in (
        "1", "true", "yes", "on",
    )


# M26 #100 — ENABLE_SPEC_FIELD_NORM (default OFF). When ON, `spec_raw` is
# recomputed pair-relatively in `_normalize_scores`: each schema field
# contributes a unit-free 0..1 score (pair min-max via _magnitude_aware_ratio;
# a >=10x same-field magnitude gap reads as a unit/notation tie; a one-sided
# field is a genuine 1.0 vs 0.0 advantage), the product score is the mean over
# the UNION of populated fields (missing fields dilute, never concentrate),
# and the coverage discount uses TOTAL schema fields as its divisor basis:
# `mean * (0.5 + scored_fields / total_fields)` (PO-rubric-01 + PO-rubric-02).
# Read LIVE per call (the response_builder._gpt_winner_lever_enabled idiom, NOT
# the module-cached _bundle_c_scoring_enabled) so a Railway flip needs no
# restart and monkeypatch.setenv alone works in tests.
def _spec_field_norm_enabled() -> bool:
    import os
    return os.environ.get("ENABLE_SPEC_FIELD_NORM", "").strip().lower() in (
        "1", "true", "yes", "on",
    )


# M26 #101 — ENABLE_MISSING_DIM_RENORM (default OFF). When ON, a dimension
# whose source signal is missing for at least one but not ALL products is
# EXCLUDED from every product's `overall` and the remaining weights are
# renormalized to 1.0, so a data void can no longer collect the injected
# MISSING_SCORE=50 and outrank a genuinely measured bad signal
# (PO-rubric-03). Missingness is read from the authoritative `_<dim>_missing`
# flags — NEVER `== MISSING_SCORE` value-equality (see count_missing_dim_cells
# / _cell_missing: a real 2.5-star review normalizes to exactly 50.0).
# Composition with ENABLE_BUNDLE_C_SCORING (both states): that flag gates ONE
# site — the per-dim raw-key emission in _compute_raw_scores (None vs the 50
# sentinel). The renormalization reads only the `_<dim>_missing` flags and the
# normalized `breakdown`, both of which are identical under either bundle-C
# state, so this fix behaves the same whether bundle-C is ON or OFF.
# Read LIVE per call for the same reasons as _spec_field_norm_enabled.
def _missing_dim_renorm_enabled() -> bool:
    import os
    return os.environ.get("ENABLE_MISSING_DIM_RENORM", "").strip().lower() in (
        "1", "true", "yes", "on",
    )


# W4-6a (PO-RUBRIC-01) — ENABLE_VALUE_DIM_PARTIAL_SIGNAL (default OFF). When ON
# the value dimension leaves the EMITTED `missing_data` list only when every
# product is priced AND `_spec_missing` is equal across the pair (the same value
# formula on both sides, ruling R1). Internal missingness reads keep the legacy
# list, so V moves no arithmetic. Read LIVE per call.
def _value_dim_partial_signal_enabled() -> bool:
    import os
    return os.environ.get("ENABLE_VALUE_DIM_PARTIAL_SIGNAL", "").strip().lower() in (
        "1", "true", "yes", "on",
    )


# W4-6a (PO-RUBRIC-02) — ENABLE_TIE_IS_NOT_MISSING (default OFF). When ON a B0-A
# array tie-collapse fires only when the tied signal is SPARSE on every product.
# Coupled: always False while ENABLE_MISSING_DIM_RENORM is ON (ruling R5 —
# uncoupled it re-opens the #101 inversion). Read LIVE per call.
def _tie_is_not_missing_enabled() -> bool:
    if _missing_dim_renorm_enabled():
        return False
    import os
    return os.environ.get("ENABLE_TIE_IS_NOT_MISSING", "").strip().lower() in (
        "1", "true", "yes", "on",
    )


# W4-6a T sparsity predicates (ruling R6), on the PRODUCT dict. Each mirrors the
# raw scorer of its signal (_score_reliability / _score_popularity / _score_specs).
_SPARSE_FACT_CHECK_BUCKETS = 3


def _reliability_sparse(product: Dict[str, Any]) -> bool:
    fc = product.get("fact_check")
    if not isinstance(fc, dict):
        return True
    total = sum(
        fc.get(k) or 0
        for k in ("specs_verified", "specs_likely", "specs_flagged", "specs_unverified")
    )
    return total < _SPARSE_FACT_CHECK_BUCKETS


def _popularity_sparse(product: Dict[str, Any]) -> bool:
    try:
        return not int(product.get("review_count")) > 0
    except (TypeError, ValueError):
        return True


def _spec_sparse(product: Dict[str, Any], category: str) -> bool:
    # Ruling R2: with no numeric spec direction (fashion, other) every populated
    # field is presence credit, so a 1.0 == 1.0 tie is not a measurement.
    if not HIGHER_IS_BETTER_BY_CATEGORY.get(category) and not LOWER_IS_BETTER_BY_CATEGORY.get(category):
        return True
    specs = product.get("specs")
    if not isinstance(specs, dict):
        return True
    schema_key = category if category in CATEGORY_SPEC_SCHEMAS else "other"
    fields = [f for f in CATEGORY_SPEC_SCHEMAS[schema_key] if f not in NON_SCORING_SPEC_KEYS]
    populated = sum(1 for f in fields if specs.get(f) and specs.get(f) != "N/A")
    return populated / len(fields) < CATEGORY_MIN_COVERAGE.get(schema_key, 0.3)


# M26 #100 — within a single schema field, a >=10x magnitude gap between two
# comparable products is overwhelmingly a unit/notation artifact ("5000mAh" vs
# "Up to 29 hours video playback"; "1 TB" vs "128 GB"), not merit — the same
# order-of-magnitude discipline as the price extractor's 10x/100x per-unit
# decoy guard. Such a pair reads as a tie at the 0.5 midpoint.
_SPEC_FIELD_UNIT_MISMATCH_RATIO = 10.0


# Bundle C § 3b + § 3e — per-category 5-tier breakpoints (BHD).
# Each entry is an ordered list of (upper_bound_exclusive, tier_label) tuples;
# walked low-to-high so the first range a price falls under wins. The final
# tuple uses float("inf") so any price above the last named bound lands in
# the top tier (or 'luxury' for categories that fold top_tier per § 3e:
# supplements + grocery — no real top_tier market in GCC for those).
PRICE_TIERS_BY_CATEGORY: dict = {
    "electronics": [(100, "budget"), (400, "mid"), (800, "premium"), (2000, "luxury"), (float("inf"), "top_tier")],
    "supplements": [(11, "budget"), (30, "mid"), (60, "premium"), (float("inf"), "luxury")],   # top_tier folded
    "fashion":     [(30, "budget"), (150, "mid"), (500, "premium"), (2000, "luxury"), (float("inf"), "top_tier")],
    "fragrances":  [(30, "budget"), (80, "mid"), (180, "premium"), (500, "luxury"), (float("inf"), "top_tier")],
    "skincare":    [(11, "budget"), (40, "mid"), (100, "premium"), (300, "luxury"), (float("inf"), "top_tier")],
    "haircare":    [(15, "budget"), (40, "mid"), (100, "premium"), (200, "luxury"), (float("inf"), "top_tier")],
    "makeup":      [(15, "budget"), (50, "mid"), (120, "premium"), (300, "luxury"), (float("inf"), "top_tier")],
    "grocery":     [(5, "budget"), (15, "mid"), (50, "premium"), (float("inf"), "luxury")],     # top_tier folded
}

# Bundle C § 3f — runtime sub-scale for category="other". The default
# `other_light` sub-scale extends the legacy flat PRICE_TIERS with a 500+
# top_tier slot so back-compat one-arg _detect_price_tier(price) calls
# remain stable for the budget/mid/premium boundaries.
_OTHER_SUBSCALE_TIERS: dict = {
    "other_light": [(11, "budget"), (57, "mid"), (189, "premium"), (500, "luxury"), (float("inf"), "top_tier")],
    "other_mid":   [(30, "budget"), (120, "mid"), (400, "premium"), (1000, "luxury"), (float("inf"), "top_tier")],
    "other_high":  [(300, "budget"), (1500, "mid"), (5000, "premium"), (15000, "luxury"), (float("inf"), "top_tier")],
    "other_ultra": [(5000, "budget"), (15000, "mid"), (40000, "premium"), (100000, "luxury"), (float("inf"), "top_tier")],
}


def _detect_other_subscale(p1: float, p2: float) -> str:
    """Bundle C § 3f — pick a sub-scale for the 'other' category based on
    the geometric mean of the two comparison prices. Cars at ~5000 + 6000
    BHD give gm ~5477 → other_ultra; snacks at 2 + 4 BHD give gm ~2.83 →
    other_light. The geometric mean dampens extreme spreads so the chosen
    sub-scale reflects the comparison's overall price magnitude."""
    import math as _math
    gm = _math.sqrt(max(p1, 0.0) * max(p2, 0.0))
    if gm < 30:
        return "other_light"
    if gm < 300:
        return "other_mid"
    if gm < 5000:
        return "other_high"
    return "other_ultra"


def _detect_price_tier(price_bhd: float, category: str = "other", *, comparison_prices=None) -> str:
    """Bundle C § 3b/3e/3f — return the tier label for a price in a category.

    Walks the per-category breakpoint list low-to-high. For category='other'
    with `comparison_prices=[p1, p2]` provided, the geometric-mean sub-scale
    picker (§ 3f) decides the breakpoint table; otherwise falls back to the
    `other_light` sub-scale. Unknown categories also fall through to
    `other_light`.
    """
    # Per-category fixed tier maps (electronics, fashion, fragrances, etc.)
    ranges = PRICE_TIERS_BY_CATEGORY.get(category)
    if ranges is None:
        # category='other' (or unknown) — may use geometric-mean sub-scale.
        subscale = "other_light"
        if category == "other" and comparison_prices and len(comparison_prices) >= 2:
            try:
                p1, p2 = float(comparison_prices[0]), float(comparison_prices[1])
                if p1 > 0 and p2 > 0:
                    subscale = _detect_other_subscale(p1, p2)
            except (TypeError, ValueError):
                pass
        ranges = _OTHER_SUBSCALE_TIERS[subscale]
    for upper, tier in ranges:
        if price_bhd < upper:
            return tier
    # Defensive — ranges always terminate in float("inf"); unreachable in
    # practice but keeps the function total.
    return ranges[-1][1]


# Back-compat alias for the legacy _OTHER_LIGHT_TIERS constant — some code
# may reference it directly.
_OTHER_LIGHT_TIERS = _OTHER_SUBSCALE_TIERS["other_light"]


# Legacy flat PRICE_TIERS preserved for back-compat — derived from the
# pre-Bundle-C 4-tier set so any external import that ranges over it sees
# the same (budget, mid, premium, luxury) keys.
PRICE_TIERS = {
    "budget":  (0, 11),
    "mid":     (11, 57),
    "premium": (57, 189),
    "luxury":  (189, float("inf")),
}

# Expected quality delivery per tier (0-1 scale). Bundle C § 3b re-splits
# the legacy single luxury=0.85 into luxury=0.88 + top_tier=0.90 so the
# value-formula cross-tier penalty rises monotonically across all 5 bands.
TIER_EXPECTATIONS = {
    "budget":   0.60,
    "mid":      0.70,
    "premium":  0.80,
    "luxury":   0.88,
    "top_tier": 0.90,
}


# Bundle C § 4a — value-formula coefficients keyed by user's top priority.
# When `preferences.priorities[0]` matches a key, those (spec, price)
# weights win. First-match semantics: priorities=['quality','price'] uses
# the 'quality' row. Used only inside _compute_value_score and never
# exposed in API responses (critical rule #2: no internals in user-facing
# diagnostic reveals).
#
# S3 L3 v2 (b) lever 1 — VALUE = VALUE-FOR-MONEY. The default coefficients
# shifted spec 0.60/price 0.40 → 0.70/0.30 so "what you get" dominates "how
# cheap": a marginally-cheaper product with equal specs no longer wins the value
# dim on price alone (the S2-pinned cheaper-bias root cause — gold rewards the
# pricier product 64% of priced rows). The explicit `price` priority still
# leans price-heavy (a price-first shopper genuinely wants cheap). Coefficients
# never surface in API responses (critical rule #2).
VALUE_FORMULA_BY_PRIORITY = {
    "price":             {"spec": 0.45, "price": 0.55},
    "quality":           {"spec": 0.75, "price": 0.25},
    "durability":        {"spec": 0.70, "price": 0.30},
    "latest_features":   {"spec": 0.70, "price": 0.30},
    "brand_reputation":  {"spec": 0.70, "price": 0.30},
    "eco_friendly":      {"spec": 0.60, "price": 0.40},
    "ease_of_use":       {"spec": 0.60, "price": 0.40},
    "_default":          {"spec": 0.70, "price": 0.30},
}


# Bundle C § 7b A.9.1 — personalization chip qualitative-only contract.
# Compute applied_shifts[] from weights_used vs CATEGORY_DIMENSION_WEIGHTS
# defaults. Each shift is {dim_display, direction} ONLY — direction is
# 'up' / 'down' based on sign of delta. Magnitude is INTENTIONALLY hidden
# per critical rule #2 (no backend internals in user-facing reveals).
# Sorted by absolute magnitude descending; top 3 returned for the chip.
_APPLIED_SHIFT_NOISE_FLOOR = 0.001  # ignore <0.1% drift (rounding artifacts)


def _compute_applied_shifts(weights_used, defaults) -> list:
    """Bundle C § 7b A.9.1 — return the top 3 dim shifts as
    [{dim_display, direction}] ordered by absolute magnitude descending.

    Pure qualitative output — magnitude is computed internally for sorting
    but NEVER surfaces in the returned dicts. Empty list when:
      - either input is None/empty
      - all shifts are below the noise floor (genuinely no personalization)
    """
    if not weights_used or not defaults:
        return []
    try:
        deltas = []
        for dim, used in weights_used.items():
            default = defaults.get(dim, 0)
            delta = used - default
            if abs(delta) >= _APPLIED_SHIFT_NOISE_FLOOR:
                deltas.append((dim, delta))
        if not deltas:
            return []
        # Sort by absolute magnitude descending; keep top 3.
        deltas.sort(key=lambda kv: abs(kv[1]), reverse=True)
        out = []
        for dim, delta in deltas[:3]:
            out.append({
                "dim_display": DIMENSION_DISPLAY_NAMES.get(dim, dim),
                "direction": "up" if delta > 0 else "down",
            })
        return out
    except (TypeError, AttributeError):
        return []


def _resolve_value_coefficients(priorities=None) -> Dict[str, float]:
    """Bundle C § 4a — first-match-wins lookup against VALUE_FORMULA_BY_PRIORITY.
    Returns the (spec, price) coefficient dict for the highest-ranked priority
    that has an entry, or the default row when no priorities are supplied or
    none match. Stays internal; never bubbles into API responses."""
    if not priorities:
        return VALUE_FORMULA_BY_PRIORITY["_default"]
    for p in priorities:
        coeffs = VALUE_FORMULA_BY_PRIORITY.get(p)
        if coeffs is not None and p != "_default":
            return coeffs
    return VALUE_FORMULA_BY_PRIORITY["_default"]


# Bundle C § 5a — loosened confidence thresholds.
# - rating_strong: drop verified=True; require review_count >= 100.
# - price_strong:  drop the "method != estimated" blocker IF at least one
#                  product's source_method is in the trust set OR
#                  shopping_count >= 3 (Serper coverage alone qualifies).
# - specs_strong:  lower verified_pct >= 60 → 40, OR citation_count >= 8.
# - overall:       3 strong → high, 2 → medium, ≤1 → low (unchanged).
_PRICE_TRUST_SET = frozenset({
    "official_brand", "page_scrape", "page_scrape_rendered",
    "firecrawl", "scrapedo_rendered", "local_bhd",
    # S3 merge (v2×L1) — L1's Shopify direct-discovery emits a REAL, currency-
    # verified Bahrain BHD price (M1 convert-or-skip via /meta.json). It is local
    # data, NOT an estimate — so it earns 0 price-authority penalty like local_bhd.
    # Without this, _price_authority_delta's "all other → estimate-grade" fall-
    # through would penalise a genuine BH Shopify price −4 (inverts L1's purpose).
    "shopify_json",
    # M18 PO-fact-check-06 — the remaining genuine-BH stamps. Each of these is a
    # REAL Bahrain price (price_service._GENUINE_BH_SOURCE_METHODS): the JSON-LD
    # page scrape, the firecrawl brand-domain scraper, the 5 direct-fetch $0
    # adapters' NATIVE-BHD stamps, and the Zyte luxury render tier. The rest of
    # the system already treats all of them as genuine (7d cache TTL, showable,
    # quality_ranker, the genuine-share KPI); the trust set was the last outlier,
    # so a genuine scraped price took the FULL estimate-grade penalty — harder
    # than converted_usd's half-penalty, the exact inversion the shopify_json
    # note above documents. tests/test_price_trust_set_parity.py pins these
    # (GENUINE - TRUST must stay empty) so a future genuine method cannot
    # silently drift out again.
    "page_scrape_jsonld", "firecrawl_brand_domain",
    "woo_store_api", "salla_api", "occ_rest_bhd",
    "magento_graphql_bhd", "rest_json_bhd", "zyte_render_bhd",
})


def _product_review_count(p: Dict[str, Any]) -> int:
    val = p.get("review_count")
    try:
        return int(val) if val is not None else 0
    except (TypeError, ValueError):
        return 0


def _product_shopping_count(p: Dict[str, Any]) -> int:
    val = p.get("shopping_count")
    try:
        return int(val) if val is not None else 0
    except (TypeError, ValueError):
        return 0


def _product_source_method(p: Dict[str, Any]) -> str:
    price = p.get("price") or {}
    if not isinstance(price, dict):
        return "estimated"
    return price.get("source_method") or "estimated"


# ---------------------------------------------------------------------------
# S3 L3 v2 — PRICE-AUTHORITY AS A SCORE FACTOR (Ahmed pivot 2026-06-13).
# "Facts beat estimates" lives IN the genuine overall score, not a winner_index
# flip. A real Bahrain price (source_method in _PRICE_TRUST_SET) is the product's
# HONEST score → no penalty. An `estimated` price is the UNCERTAIN score → a
# modest penalty (display-honest shape: discount the estimate, don't inflate the
# real). `converted_usd` is a real converted figure but not local data → a
# SMALLER penalty. The penalty is applied to each product's `overall` BEFORE the
# argmax, so the winner emerges from the score + the effect is visible +
# consistent everywhere (rings/verdict/share/eval all argmax the same overall).
#
# MAGNITUDE: WINNER_PRICE_AUTHORITY_POINTS (the estimate penalty, on the 0-100
# overall scale). Sized SMALLER than a decisive real-signal lead so a clearly-
# better estimated product still wins; only genuine close calls tip to facts.
# Tunable post-measurement via the env (offline sweep over captured bodies).
# ---------------------------------------------------------------------------

_DEFAULT_PRICE_AUTHORITY_POINTS = 4.0
_CONVERTED_USD_PENALTY_RATIO = 0.5  # converted_usd penalty = ratio * estimate penalty


def _price_authority_points() -> float:
    import os
    raw = os.environ.get("WINNER_PRICE_AUTHORITY_POINTS")
    if raw is None:
        return _DEFAULT_PRICE_AUTHORITY_POINTS
    try:
        return max(0.0, float(raw))
    except (TypeError, ValueError):
        return _DEFAULT_PRICE_AUTHORITY_POINTS


def _price_authority_delta(product: Dict[str, Any]) -> float:
    """Return the additive authority adjustment (<= 0) for a product's `overall`,
    keyed on price provenance. Real BH price → 0 (honest score stands);
    `estimated` → −points; `converted_usd` → −(ratio*points) (real figure, not
    local). All other non-trust methods treated as estimate-grade."""
    method = _product_source_method(product)
    if method in _PRICE_TRUST_SET:
        return 0.0
    pts = _price_authority_points()
    if method == "converted_usd":
        return -pts * _CONVERTED_USD_PENALTY_RATIO
    return -pts


# S3 L3 v2 (b) lever 2 — value-dim WEIGHT reduction hatch. The value dim rewards
# cheapness (S2 root cause); WINNER_VALUE_WEIGHT_SCALE (default 1.0 = no change)
# scales the value-type dim's category weight, redistributing the freed weight
# proportionally across the non-value dims so genuine quality drives the pick.
# Deterministic post-data → offline-sweepable. The FINAL default lands by
# Ahmed's sign-off on the measured sweep.
def _value_weight_scale() -> float:
    import os
    raw = os.environ.get("WINNER_VALUE_WEIGHT_SCALE")
    if raw is None:
        return 1.0
    try:
        return max(0.0, float(raw))
    except (TypeError, ValueError):
        return 1.0


# M20 #103 — the LEGACY universal sensitivity key space -> the raw SIGNAL each
# key stands for. `behavior_service.TAB_DIMENSION_MAP` emits these keys and every
# profile already stored in the DB uses them, so the translation to category dims
# happens at APPLICATION time; rewriting the emitter would strand every existing
# profile.
_LEGACY_SENSITIVITY_SIGNAL = {
    "spec_score": "spec",
    "review_score": "review",
    "price_score": "value",
}


def _behavioral_dim_translation_enabled() -> bool:
    """M20 #103 flag reader — ENABLE_BEHAVIORAL_DIM_TRANSLATION (default OFF).

    Gates BOTH halves of the fix: the legacy-key -> category-dim translation in
    `apply_behavioral_adjustments`, and the effect-based `scoring_method` label in
    `compute_scores` (the label is a documented contract clients read, so it must
    not shift under them mid-release). Read live so a Railway flip / monkeypatch
    takes effect without a restart.
    """
    import os
    return os.environ.get("ENABLE_BEHAVIORAL_DIM_TRANSLATION", "").strip().lower() in (
        "1", "true", "yes", "on",
    )


def _translate_sensitivity(sensitivity: Dict[str, Any], category: str) -> Dict[str, float]:
    """M20 #103 — re-key a legacy universal sensitivity dict onto the CATEGORY's
    own dimensions: legacy key -> raw signal -> the dim carrying that signal.

    The dim is resolved by inverting `_DIMENSION_SIGNAL_MAP` (the same single
    source of truth `_scale_value_weight` already uses) rather than a literal
    table, so a category whose signal map carries no dim for one of the signals
    simply DROPS that key instead of raising.

    Each legacy key lands on exactly ONE primary dim — `spec_score` feeds the
    'spec' dim and never also 'spec_secondary'. Splitting one tab's dwell across
    two dims would double-count the signal inside the +/-10% budget and make the
    cap meaningless.

    A key that is not in the legacy space passes through unchanged, so a profile
    already written in category-dim keys keeps working.
    """
    dim_map = ScoringService._DIMENSION_SIGNAL_MAP.get(
        category, ScoringService._DIMENSION_SIGNAL_MAP["other"]
    )
    signal_to_dim: Dict[str, str] = {}
    for dim, signal in dim_map.items():
        signal_to_dim.setdefault(signal, dim)

    translated: Dict[str, float] = {}
    for key, value in sensitivity.items():
        signal = _LEGACY_SENSITIVITY_SIGNAL.get(key)
        if signal is None:
            translated[key] = value
            continue
        dim = signal_to_dim.get(signal)
        if dim is None:
            continue
        translated[dim] = translated.get(dim, 0.0) + value
    return translated


def _weights_differ(a: Dict[str, float], b: Dict[str, float]) -> bool:
    """M20 #103 — compare two weight dicts at the SAME 4-decimal rounding that
    `weights_used` is serialized with, so float noise can never flip the
    `scoring_method` label."""
    return {k: round(v, 4) for k, v in a.items()} != {k: round(v, 4) for k, v in b.items()}


def _scale_value_weight(weights: Dict[str, float], category: str) -> Dict[str, float]:
    """Scale the value-type dim's weight by WINNER_VALUE_WEIGHT_SCALE, redistribute
    the freed weight proportionally across the non-value dims, renormalize. No-op
    at scale 1.0. The value-type dim(s) are identified via _DIMENSION_SIGNAL_MAP."""
    scale = _value_weight_scale()
    if scale == 1.0:
        return weights
    dim_map = ScoringService._DIMENSION_SIGNAL_MAP.get(
        category, ScoringService._DIMENSION_SIGNAL_MAP["other"]
    )
    value_dims = {d for d, sig in dim_map.items() if sig == "value" and d in weights}
    if not value_dims:
        return weights
    out = dict(weights)
    freed = 0.0
    for d in value_dims:
        new_w = out[d] * scale
        freed += out[d] - new_w
        out[d] = new_w
    # Redistribute the freed weight proportionally across the non-value dims.
    non_value = {d: w for d, w in out.items() if d not in value_dims}
    nv_total = sum(non_value.values())
    if nv_total > 0 and freed > 0:
        for d in non_value:
            out[d] += freed * (non_value[d] / nv_total)
    total = sum(out.values())
    if total > 0:
        out = {k: v / total for k, v in out.items()}
    return out


# ---------------------------------------------------------------------------
# S3 L3 v2 — build_winner_evidence: qualitative reasons describing the GENUINE
# winner (the plain argmax of the authority-adjusted overall). NO winner_index
# flip, NO coefficients/caps/percentages (no_backend_internals_in_reveals).
# Reasons drawn from: real Bahrain price provenance, stronger review signal, and
# spec-lead — whichever genuinely favour the winner. Empty list when nothing
# clearly distinguishes the winner (close calls keep quiet rather than fabricate).
# ---------------------------------------------------------------------------


def _has_real_price(p: Dict[str, Any]) -> bool:
    """True iff the product carries a real (non-estimated) Bahrain-relevant
    price. `_PRICE_TRUST_SET` is the authoritative 'real data' set; everything
    else (`estimated`, `converted_usd`) is NOT a real local price."""
    return _product_source_method(p) in _PRICE_TRUST_SET


def _product_name_for_evidence(p: Dict[str, Any]) -> str:
    # M18 PO-verdict-text-05 / PO-recorded-13 — shared dedup so a brand-prefixed
    # `name` ("TOM FORD OUD WOOD 100 ML") no longer doubles into the
    # winner_evidence line ("TOM FORD TOM FORD OUD WOOD 100 ML leads ...").
    from app.services.text_sanitize import dedup_brand_name
    name = dedup_brand_name(p.get('brand', ''), p.get('name', ''))
    return name or "the winning option"


def _safe_rating_val(p: Dict[str, Any]) -> Optional[float]:
    r = p.get("rating")
    try:
        return float(r) if isinstance(r, (int, float)) else None
    except (TypeError, ValueError):
        return None


def build_winner_evidence(
    products_data: List[Dict[str, Any]],
    result_products: Dict[str, Any],
    winner_index: int,
    category: str,
) -> List[str]:
    """S3 L3 v2 — qualitative reasons backing the GENUINE winner. Reasons only
    (no numbers/coefficients/caps). Returns up to 2 reasons covering: real
    Bahrain price (when the winner has one and the runner-up does not), stronger
    reviews (clearly higher rating), and a clear overall lead. Empty when the
    winner doesn't clearly distinguish on these axes (avoids fabricated reasons
    on a genuine coin-flip)."""
    if len(products_data) != 2:
        return []
    win = products_data[winner_index]
    run = products_data[1 - winner_index]
    reasons: List[str] = []

    # Price provenance — winner has a real BH price, runner-up an estimate.
    if _has_real_price(win) and not _has_real_price(run):
        reasons.append("has a confirmed Bahrain price while the other relies on an indicative figure")

    # Review strength — winner clearly higher rated.
    rw, rr = _safe_rating_val(win), _safe_rating_val(run)
    if rw is not None and rr is not None and rw - rr >= 0.3:
        reasons.append("draws stronger reviewer ratings")

    # Overall lead — only as a fallback reason when no concrete axis fired but
    # the winner has a clear score margin (keeps a reason for a genuine lead).
    if not reasons:
        ow = result_products.get(f"product_{winner_index}", {}).get("overall")
        orun = result_products.get(f"product_{1 - winner_index}", {}).get("overall")
        try:
            if ow is not None and orun is not None and float(ow) - float(orun) >= 6.0:
                reasons.append("leads on the overall picture")
        except (TypeError, ValueError):
            pass

    if not reasons:
        return []
    name = _product_name_for_evidence(win)
    return [f"{name} {r}" for r in reasons[:2]]


def confidence_factcheck_wiring_enabled() -> bool:
    """True iff the confidence pills read the fact-check's own truth signals
    (issue #109, default OFF).

    Without it the pills are uncorrelated with verification BY CONSTRUCTION:
    the specs leg counts unverified/flagged fields as "citations" (>=4 spec
    fields guarantees at least an acceptable pill regardless of verification),
    and the price leg never reads `fact_check.price_verified` at all (a strong
    price pill ships beside a recorded 75% deviation). Read PER CALL from
    os.getenv (the price_service.exact_gate_enabled idiom); default OFF is
    byte-identical to f2481b9.

    ⛔ HARD ACTIVATION ORDER — do not flip until BOTH upstream flags are on and
    canaried: (1) ENABLE_SPEC_CONFIDENCE_CACHE (#107 — otherwise
    specs_verified+specs_likely is 0 on every warm comparison and the specs
    pill goes weak on essentially all production traffic), then
    (2) ENABLE_FACTCHECK_CURRENCY_NORMALIZATION (#106 — otherwise
    price_verified=False fires on CORRECT genuine BHD prices compared against
    USD shopping rows and the demotion punishes exactly the prices the
    correctness program produces).
    W4-7: ENABLE_FACTCHECK_SHOPPING_KEY (Part C) goes immediately BEFORE (2)
    (otherwise #106 is inert on brand-repeating names), and
    ENABLE_CITATION_RUBRIC_V2 (#108) is part of the same fact-check truth
    chain and must be canaried before this flag (PO-FACTCHECK-CONFIDENCE-10).
    """
    return os.getenv("ENABLE_CONFIDENCE_FACTCHECK_WIRING", "").strip().lower() in (
        "true", "1", "yes", "on",
    )


def reliability_unchecked_absence_enabled() -> bool:
    """W4-7 Part A (default OFF, read PER CALL). Coupled (ruling R2): always False
    while ENABLE_MISSING_DIM_RENORM is OFF -- a one-sided None on the legacy
    MISSING_SCORE path would let unchecked beat measured-bad (#101)."""
    if not _missing_dim_renorm_enabled():
        return False
    return os.getenv("ENABLE_RELIABILITY_UNCHECKED_ABSENCE", "").strip().lower() in (
        "true", "1", "yes", "on",
    )


def confidence_single_computation_enabled() -> bool:
    """W4-7 Part B (default OFF, read PER CALL): the pills read ONE computation,
    in the builder, after the price-pending chokepoint."""
    return os.getenv("ENABLE_CONFIDENCE_SINGLE_COMPUTATION", "").strip().lower() in (
        "true", "1", "yes", "on",
    )


def factcheck_shopping_key_enabled() -> bool:
    """W4-7 Part C (default OFF, read PER CALL): the fact-check readers use the
    shopping-cache key `_get_price` wrote (`_shopping_cache_key`)."""
    return os.getenv("ENABLE_FACTCHECK_SHOPPING_KEY", "").strip().lower() in (
        "true", "1", "yes", "on",
    )


def _product_fact_check_pcts(p: Dict[str, Any]) -> tuple[int, int]:
    """Return (verified_pct, citation_count). Tolerates two shapes:
    legacy {specs_verified, specs_likely, specs_unverified, specs_flagged}
    OR new {verified_pct, citation_count}.

    #109 (flag ON): citation_count is verified + likely — the fields that were
    actually cited — not the raw field count; `likely` is a real citation that
    merely could not be fully cross-checked, while unverified/flagged fields
    are the defect the old count smuggled in. verified_pct keeps the full
    total as denominator ("fields we tried to verify"). The pre-shaped
    {verified_pct, citation_count} early return is an external contract for a
    differently-shaped payload and is untouched in both modes.
    """
    fc = p.get("fact_check") or {}
    if not isinstance(fc, dict):
        return 0, 0
    if "verified_pct" in fc or "citation_count" in fc:
        return int(fc.get("verified_pct") or 0), int(fc.get("citation_count") or 0)
    verified = int(fc.get("specs_verified") or 0)
    likely = int(fc.get("specs_likely") or 0)
    unverified = int(fc.get("specs_unverified") or 0)
    flagged = int(fc.get("specs_flagged") or 0)
    total = verified + likely + unverified + flagged
    verified_pct = round((verified / total) * 100) if total > 0 else 0
    if confidence_factcheck_wiring_enabled():
        return verified_pct, verified + likely
    return verified_pct, total


def _product_price_factcheck_contradicts(p: Dict[str, Any]) -> bool:
    """#109 — True iff the product's own fact-check CONTRADICTS its price:
    `price_verified is False` AND a recorded deviation at/over the check's own
    30% tolerance.

    Deliberately identity-tested, never falsy-tested: the #106 unknown verdict
    (`price_verified: None`) and an absent deviation (`price_deviation_pct:
    None` — no comparable rows) are ABSENCE of evidence, not contradiction,
    and must never demote. Defensive throughout — compute_confidence must
    never raise (response_builder wraps it in a bare except that would
    silently degrade every leg to weak and hide a bug here).
    """
    fc = p.get("fact_check") or {}
    if not isinstance(fc, dict):
        return False
    if fc.get("price_verified") is not False:
        return False
    deviation = fc.get("price_deviation_pct")
    if not isinstance(deviation, (int, float)) or isinstance(deviation, bool):
        return False
    return deviation >= 30


def _classify_leg(strong: bool, near_strong: bool) -> str:
    """Map two-stage threshold check → user-facing leg strength enum."""
    if strong:
        return "strong"
    if near_strong:
        return "acceptable"
    return "weak"


def compute_confidence(
    products: List[Dict[str, Any]],
    cached: bool = False,
) -> Dict[str, Any]:
    """Bundle C § 5a — module-level confidence with loosened thresholds.

    New contract:
      {
        "legs": {"price": "strong|acceptable|weak", "reviews": ..., "specs": ...},
        "overall": "high|medium|low",      # backwards-compat per spec § 5d
        "price": {...details...},          # legacy per-leg detail dicts
        "rating": {...},
        "specs": {...},
      }

    Per-leg strength reads across ALL supplied products (e.g. price_strong
    fires if ANY product has trust-set source_method OR shopping_count >= 3).
    Frontend renders the 3 pills (Section B.7); legacy `overall` stays so
    existing consumers keep parsing.
    """
    products = products or []
    if not products:
        return {
            "legs": {"price": "weak", "reviews": "weak", "specs": "weak"},
            "overall": "low",
            "price": {"source_count": 0, "method": "estimated", "freshness": "live" if not cached else "cached"},
            "rating": {"review_count": 0, "source": None, "verified": False},
            "specs": {"verified_pct": 0, "citation_count": 0},
        }

    # --- reviews leg ---------------------------------------------------------
    max_reviews = max((_product_review_count(p) for p in products), default=0)
    reviews_strong = max_reviews >= 100
    reviews_acceptable = max_reviews >= 50

    # --- price leg -----------------------------------------------------------
    any_trust_method = any(_product_source_method(p) in _PRICE_TRUST_SET for p in products)
    max_shopping = max((_product_shopping_count(p) for p in products), default=0)
    price_strong = any_trust_method or max_shopping >= 3
    price_acceptable = max_shopping >= 2
    # #109 (flag ON) — when ANY product's own fact-check contradicts its price
    # (price_verified is False at >=30% recorded deviation), cap the price leg
    # at "acceptable": a strong pill must not ship beside the check's own
    # contradiction. Unknown verdicts (None) never demote. Flag OFF: skipped,
    # byte-identical.
    if confidence_factcheck_wiring_enabled() and price_strong:
        if any(_product_price_factcheck_contradicts(p) for p in products):
            price_strong = False
            price_acceptable = True

    # --- specs leg -----------------------------------------------------------
    best_pct = 0
    best_citations = 0
    for p in products:
        pct, citations = _product_fact_check_pcts(p)
        best_pct = max(best_pct, pct)
        best_citations = max(best_citations, citations)
    specs_strong = best_pct >= 40 or best_citations >= 8
    specs_acceptable = best_pct >= 20 or best_citations >= 4

    legs = {
        "price":   _classify_leg(price_strong, price_acceptable),
        "reviews": _classify_leg(reviews_strong, reviews_acceptable),
        "specs":   _classify_leg(specs_strong, specs_acceptable),
    }

    strong_count = sum(1 for v in legs.values() if v == "strong")
    if strong_count >= 3:
        overall = "high"
    elif strong_count >= 2:
        overall = "medium"
    else:
        overall = "low"

    # Legacy per-leg detail dicts — preserved so older consumers
    # (admin dashboards, history serializers) keep working.
    product0 = products[0] or {}
    price_data = product0.get("price") if isinstance(product0.get("price"), dict) else {}
    source_method = (price_data or {}).get("source_method", "estimated")
    if source_method in ("local_bhd", "page_scrape", "page_scrape_rendered"):
        method = "retailer_verified"
    elif source_method == "converted_usd":
        method = "converted"
    else:
        method = source_method or "estimated"
    rating_source = product0.get("rating_source") if isinstance(product0, dict) else None
    return {
        "legs": legs,
        "overall": overall,
        "price": {
            "source_count": _product_shopping_count(product0),
            "method": method,
            "freshness": "live" if not cached else "cached",
        },
        "rating": {
            "review_count": _product_review_count(product0),
            "source": rating_source.get("name") if isinstance(rating_source, dict) else None,
            "verified": bool(product0.get("rating_verified")),
        },
        "specs": {
            "verified_pct": _product_fact_check_pcts(product0)[0],
            "citation_count": _product_fact_check_pcts(product0)[1],
        },
    }


def _compute_value_score(
    spec_score: float,
    price_score: float,
    priorities=None,
    *,
    price_tier: str = "mid",
    is_cross_tier: bool = False,
    spec_missing: bool | None = None,
    price_missing: bool | None = None,
) -> float:
    """Bundle C § 4a — module-level value-formula entry point. Resolves
    priority-driven coefficients from VALUE_FORMULA_BY_PRIORITY and combines
    spec + price scores accordingly. For cross-tier comparisons the legacy
    TIER_EXPECTATIONS penalty still applies (spec § 4a cross-tier note —
    A.6.3 narrows the delivery multiplier further).

    `priorities` is the user's ordered priority list (e.g. ['price','durability']).
    Backwards-compat: the ScoringService._compute_value_score method below
    delegates here, passing the preferences it received via _normalize_scores.

    S3 L3 v2 [gate re-review — B value-score site] `spec_missing`/`price_missing`
    are the AUTHORITATIVE per-signal missing flags (`_spec_missing`/`_price_missing`
    from _compute_raw_scores). When provided, missingness is read from THEM, not
    `== MISSING_SCORE` value-equality — a real spec/price that normalizes to
    EXACTLY 50.0 (== the sentinel) is a genuine middling score and must BLEND, not
    drop a real contribution. Default None → legacy `== MISSING_SCORE` fallback so
    the many scalar-only callers (and their tests) keep their sentinel semantics."""
    # Sparse-signal fallbacks (mirror legacy method semantics — MISSING_SCORE
    # behavior preserved for legacy callers; flag-on None propagation handled
    # by upstream A.4.9 dim omission).
    if spec_score is None and price_score is None:
        return MISSING_SCORE
    if spec_score is None:
        return price_score
    if price_score is None:
        return spec_score
    # Authoritative when flags are supplied; else legacy value-equality.
    spec_gone = spec_missing if spec_missing is not None else (spec_score == MISSING_SCORE)
    price_gone = price_missing if price_missing is not None else (price_score == MISSING_SCORE)
    if spec_gone and price_gone:
        return MISSING_SCORE
    if spec_gone:
        return price_score
    if price_gone:
        return spec_score

    if is_cross_tier:
        expected = TIER_EXPECTATIONS.get(price_tier, 0.7) * 100
        delivery = spec_score
        value = 50 + (delivery - expected) * 0.8
        return round(max(0, min(100, value)), 1)

    coeffs = _resolve_value_coefficients(priorities)
    return round(spec_score * coeffs["spec"] + price_score * coeffs["price"], 1)

# Category-specific minimum coverage thresholds for spec penalty
CATEGORY_MIN_COVERAGE = {
    "electronics": 0.5, "fashion": 0.3, "fragrances": 0.3,
    "supplements": 0.4, "makeup": 0.35, "skincare": 0.35,
    "haircare": 0.35, "grocery": 0.3, "other": 0.3,
}


DIMENSION_DISPLAY_NAMES = {
    # Electronics
    "performance_score": "performance", "build_quality_score": "build quality",
    "feature_score": "features", "ecosystem_score": "ecosystem", "futureproof_score": "future-proofing",
    # Grocery
    "nutrition_score": "nutrition", "ingredient_score": "ingredients", "taste_score": "taste",
    "serving_value_score": "value per serving", "dietary_score": "dietary fit", "availability_score": "availability",
    # Supplements
    "efficacy_score": "efficacy", "safety_score": "safety", "dosage_score": "dosage",
    "form_score": "form", "trust_score": "trust",
    # Makeup
    "shade_score": "shade match", "skin_compat_score": "skin compatibility",
    "finish_score": "finish", "ingredient_safety_score": "ingredient safety", "perf_value_score": "performance value",
    # Skincare
    "actives_score": "active ingredients", "evidence_score": "efficacy evidence",
    "formulation_score": "formulation", "sensory_score": "sensory experience", "results_value_score": "results value",
    # Haircare
    "hair_match_score": "hair type match", "results_score": "results", "scent_score": "scent",
    "multi_value_score": "multi-benefit value", "scalp_score": "scalp safety",
    # Fragrances
    "character_score": "scent character", "longevity_score": "longevity", "projection_score": "projection",
    "versatility_score": "versatility", "wear_value_score": "value per wear", "presentation_score": "presentation",
    # Fashion
    "craft_score": "craftsmanship", "fit_score": "fit & comfort", "style_score": "style",
    "durability_score": "durability", "heritage_score": "brand heritage", "cpw_score": "cost per wear",
    # Other / Shared
    "function_score": "core function", "build_score": "build quality", "review_score": "reviews",
    "value_score": "value", "reliability_score": "reliability", "feature_match_score": "feature match",
}


class ScoringService:
    """Deterministic scoring engine for product comparisons.

    Uses category-specific dimensions (6 per category) instead of a universal set.
    Each category has its own dimension keys, weights, and priority adjustments.
    """

    def compute_scores(
        self,
        products_data: List[Dict[str, Any]],
        preferences: Optional[Dict[str, Any]] = None,
        behavior_profile: Optional[Dict[str, Any]] = None,
        session_signals: Optional[Dict[str, Any]] = None,
        cohort_profile: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Compute scores for a list of products using category-specific dimensions.

        S3 L3 v2 (c): `cohort_profile` (the cohort-seeded preferences shape
        {priorities, ...}) nudges the dimension weights toward the cohort's
        inferred priorities (±10% cap), applied ONLY when no EXPLICIT preferences
        are supplied — explicit prefs are the stronger ±30% signal and win.
        """
        if not products_data or len(products_data) < 2:
            return self._empty_result(len(products_data))

        # KEYSTONE FIX: canonicalize the product category ("Fragrances" ->
        # "fragrances") so it keys CATEGORY_DIMENSIONS / CATEGORY_PRIORITY_
        # ADJUSTMENTS correctly. Without this a capital-cased category fell to
        # "other", surfacing build_score ("Build" dim) on a perfume and
        # reweighting generic dims under priority personalization.
        category = canonicalize_category(products_data[0].get("category"))
        if category not in CATEGORY_DIMENSIONS:
            category = "other"
        weights = self._compute_weights(preferences, category)

        # M20 #103 — when the flag is on, `scoring_method` is derived from what
        # ACTUALLY moved the weights instead of which inputs were merely present.
        label_by_effect = _behavioral_dim_translation_enabled()
        prefs_moved = bool(preferences) and label_by_effect and _weights_differ(
            weights, self._compute_weights(None, category)
        )

        # S3 L3 v2 (c) — cohort priors into the score weights, ONLY when the user
        # has no explicit preferences (cohort is the weak inferred default).
        cohort_applied = False
        if not preferences and cohort_profile and cohort_profile.get("priorities"):
            new_weights = self.apply_cohort_adjustments(weights, cohort_profile, category)
            cohort_applied = new_weights != weights
            weights = new_weights

        # Apply behavioral and session adjustments (layered on top of explicit preferences)
        behavioral_moved = False
        if behavior_profile:
            before_behavioral = dict(weights)
            weights = self.apply_behavioral_adjustments(weights, behavior_profile, category)
            behavioral_moved = label_by_effect and _weights_differ(weights, before_behavioral)
        if session_signals:
            before_session = dict(weights)
            weights = self.apply_session_signals(weights, session_signals)
            behavioral_moved = behavioral_moved or (
                label_by_effect and _weights_differ(weights, before_session)
            )

        # INC-PCT1 (ENABLE_PRICE_PCT_TRUTH, default OFF): the switch is read ONCE here, per call;
        # the pair's price basis is stamped on the result below and every later reader follows it.
        basis = pair_price_basis(products_data, category) if price_pct_truth_enabled() else None
        per_ml = basis is not None and basis.get("mode") == "per_ml"

        # Compute raw dimension scores for each product
        raw_scores = []
        for i, product in enumerate(products_data):
            if per_ml:  # INC-PCT1: the size of this slot's price reaches its raw scores
                raw_scores.append(self._compute_raw_scores(product, category, per_ml_size=basis["sizes_ml"][i]))
            else:
                raw_scores.append(self._compute_raw_scores(product, category))

        # Normalize scores relative to each other (0-100 scale).
        # Bundle C § 4a: pass `preferences` so the value-formula can read
        # priorities and apply VALUE_FORMULA_BY_PRIORITY coefficients.
        normalized, price_tiers, is_cross_tier = self._normalize_scores(
            raw_scores, products_data, category, preferences=preferences,
        )

        # Compute overall weighted score for each product
        dims = CATEGORY_DIMENSIONS.get(category, CATEGORY_DIMENSIONS["other"])

        # M26 #101 (default OFF) — pre-pass: a dim whose source signal is
        # missing for at least one but not ALL products is excluded from EVERY
        # product's overall (weights renormalized), so the injected
        # MISSING_SCORE=50 can no longer let a data void outrank a genuinely
        # measured bad signal. Missingness comes from the authoritative
        # `_<dim>_missing` flags set in _normalize_scores — never `== 50.0`
        # value-equality (a real 2.5-star review normalizes to exactly 50.0;
        # see count_missing_dim_cells/_cell_missing). Both-sided-missing dims
        # keep today's behavior. Independent of ENABLE_BUNDLE_C_SCORING in
        # both its states: that flag's single site is the per-dim raw-key
        # emission in _compute_raw_scores, which neither the `_<dim>_missing`
        # flags nor the normalized breakdown read here depend on.
        renorm_enabled = _missing_dim_renorm_enabled()
        one_sided_dims: List[str] = []
        if renorm_enabled:
            n_products = len(raw_scores)
            for dim in dims:
                missing_count = sum(
                    1 for rs in raw_scores if rs.get(f"_{dim}_missing")
                )
                if 0 < missing_count < n_products:
                    one_sided_dims.append(dim)

        # M26b P1-B — the effective (non-excluded) set can be non-empty yet
        # carry ZERO distinguishing signal: every residual dim flagged missing
        # for ALL products AND sentinel-valued (== MISSING_SCORE) for all of
        # them. The prod-common shape is "5 one-sided + 1 both-sided-missing"
        # (reliability/fact_check absent on BOTH sides; near-tied specs also
        # both-collapse via the B0-A v2.2 tie-collapse), which slips past the
        # effective_total == 0 guard and lets the comparison be decided by
        # sentinel-only dims (dead parity -> argmax -> product order). Treat it
        # as the SAME degenerate case: fall back to the legacy sum, where the
        # measured product's one-sided real signal is visible again.
        #   The sentinel-value co-condition is what keeps this from firing on
        # the "identical specs + real equal prices" shape: there the value dim
        # is FLAGGED missing on both sides (value := spec-OR-price missing, and
        # identical specs both-collapse) yet carries a genuine price-driven
        # breakdown value (e.g. 75.0 != 50) — real, pairwise-equal signal the
        # renormalized parity must keep (the legacy sum would resurrect the
        # PO-rubric-03 no-data-beats-bad-data inversion for exactly that
        # fixture). The == MISSING_SCORE check is safe from the 2.5-star
        # collision because the `_<dim>_missing` flag gate runs FIRST — a
        # genuine 2.5-star 50.0 is never flagged missing, so its dim never
        # reaches the value-equality test.
        renorm_degenerate = False
        effective_weights: Dict[str, float] = {}
        effective_weight_total = 0.0
        if renorm_enabled and one_sided_dims:
            effective_weights = {
                d: w for d, w in weights.items() if d not in one_sided_dims
            }
            effective_weight_total = sum(effective_weights.values())
            sentinel_only = bool(effective_weights) and all(
                all(rs.get(f"_{d}_missing") for rs in raw_scores)
                and all(
                    nb.get(d, MISSING_SCORE) == MISSING_SCORE
                    for nb in normalized
                )
                for d in effective_weights
            )
            renorm_degenerate = effective_weight_total <= 0 or sentinel_only
            if renorm_degenerate:
                # Renormalizing would either divide by zero (every dim
                # one-sided-missing) or decide the comparison on dims with no
                # measured data for ANY product. Fall back to the legacy sum.
                logger.warning(
                    "[scoring] ENABLE_MISSING_DIM_RENORM: degenerate effective "
                    "set for category=%s (%d one-sided dims, effective weight "
                    "%.4f, sentinel_only=%s) — falling back to the "
                    "un-renormalized legacy sum",
                    category, len(one_sided_dims), effective_weight_total,
                    sentinel_only,
                )

        result_products = {}
        # W4-6a V (ruling R1): the dims to drop from the EMITTED list; the
        # legacy lists stay the input of every internal read below.
        legacy_missing: Dict[str, Optional[List[str]]] = {}
        value_unstamp = set()
        if (
            _value_dim_partial_signal_enabled()
            and all(not rs.get("_price_missing") for rs in raw_scores)
            and len({bool(rs.get("_spec_missing")) for rs in raw_scores}) == 1
        ):
            sig_map = self._DIMENSION_SIGNAL_MAP.get(category, self._DIMENSION_SIGNAL_MAP["other"])
            value_unstamp = {d for d in dims if sig_map.get(d) == "value"}
        value_unstamped_idx = []
        for i, product in enumerate(products_data):
            product_key = f"product_{i}"
            breakdown = normalized[i]
            excluded_dims: Optional[List[str]] = None
            if renorm_enabled and one_sided_dims and not renorm_degenerate:
                overall = sum(
                    breakdown.get(d, MISSING_SCORE) * w / effective_weight_total
                    for d, w in effective_weights.items()
                )
                excluded_dims = list(one_sided_dims)
            else:
                overall = sum(
                    breakdown.get(dim, MISSING_SCORE) * weights.get(dim, 0)
                    for dim in weights
                )
            overall = round(max(0, min(100, overall)), 1)

            # Track which dimensions had missing data
            missing_dims = [dim for dim in dims if raw_scores[i].get(f"_{dim}_missing")]
            legacy_missing[product_key] = missing_dims if missing_dims else None
            if value_unstamp & set(missing_dims):
                missing_dims = [d for d in missing_dims if d not in value_unstamp]
                value_unstamped_idx.append(i)

            result_products[product_key] = {
                "overall": overall,
                "breakdown": {k: round(v, 1) for k, v in breakdown.items()},
                "weights_used": {k: round(v, 4) for k, v in weights.items()},
                "missing_data": missing_dims if missing_dims else None,
            }
            if renorm_enabled:
                # Additive payload key, flag-ON only (flag OFF stays
                # byte-identical to base): mirrors missing_data's shape (a
                # list, or None when nothing is excluded) so consumers —
                # build_dimensions_v2 / the FE — can stop rendering a
                # synthetic 50 bar for a cell that was never measured.
                result_products[product_key]["excluded_dims"] = excluded_dims
        if value_unstamped_idx:
            logger.info(
                "[scoring] W4-6a value dim partial: dim=%s products=%s category=%s",
                ",".join(sorted(value_unstamp)), value_unstamped_idx, category,
            )

        # S3 L3 v2 — PRICE-AUTHORITY AS A SCORE FACTOR (Ahmed pivot 2026-06-13).
        # "Facts beat estimates" now lives IN the genuine `overall` score, NOT a
        # winner_index flip. Apply the per-product authority delta (estimate /
        # converted_usd penalty; real BH price unpenalized) to `overall` BEFORE
        # the argmax. v1's A2 value-neutralization + estimate-demotion + tie-break
        # index-overrides are DROPPED — the winner is now the plain argmax of the
        # genuine score, which the frontend's argmax(scoring_v2.overall_score)
        # matches automatically (ResultsScreen.tsx) — zero FE change.
        if len(products_data) == 2:
            n_dims = len(dims)
            for i in range(len(products_data)):
                pk = f"product_{i}"
                # Guard (flag-OFF only): don't penalize an all-MISSING product —
                # its `overall` is the MISSING-driven sentinel, not a genuine
                # score, and the orchestrator returns INSUFFICIENT_DATA for the
                # both-missing case anyway. At base this exemption was harmless
                # (the measured product's real dims dominated by far more than
                # the authority delta).
                #   M26b P1-A — under ENABLE_MISSING_DIM_RENORM the exemption
                # becomes the DECIDER: the renorm excludes every dim the
                # measured product wins (one-sided by definition), the residual
                # dims land at exact parity, and then this guard makes ONLY the
                # measured product pay the estimate/converted_usd penalty — so
                # the data void outright beats the measured product (reviewer-
                # proven: 55.0 vs 51.0 both orders). Flag ON, the treatment is
                # SYMMETRIC: every product pays its own provenance delta; an
                # all-missing product is not exempt from a penalty its opponent
                # pays for the same price provenance. Subtracting from a
                # sentinel is no less honest than exempting it, and relative
                # order between two all-missing products is unchanged (equal
                # deltas). Flag OFF keeps the exemption byte-identical.
                md = legacy_missing[pk]
                if md and len(md) >= n_dims and not renorm_enabled:
                    continue
                delta = _price_authority_delta(products_data[i])
                if delta:
                    adjusted = round(max(0.0, min(100.0, result_products[pk]["overall"] + delta)), 1)
                    result_products[pk]["overall"] = adjusted

        # Determine winner — plain argmax of the genuine (authority-adjusted)
        # overall. No flip overrides anywhere.
        overalls = [result_products[f"product_{i}"]["overall"] for i in range(len(products_data))]
        winner_index = overalls.index(max(overalls))
        # M26b P2 (flag-ON only) — at EXACT parity argmax degenerates to
        # product order, which crowns a data void whenever it happens to be
        # product_0. Renormalized parity is the DESIGNED outcome for the
        # "otherwise-identical except one-sided signals" pair, so parity is
        # common under the flag, not a freak event. Deterministic, order-
        # symmetric tie-break: prefer the product with MORE measured dims
        # (fewer `missing_data` entries). Equal measured coverage keeps the
        # legacy index-0 behavior. Flag OFF is untouched (byte-identity).
        if (
            renorm_enabled
            and len(overalls) == 2
            and overalls[0] == overalls[1]
        ):
            missing_counts = [
                len(legacy_missing[f"product_{i}"] or [])
                for i in range(2)
            ]
            if missing_counts[1] < missing_counts[0]:
                winner_index = 1
        win_margin = round(abs(overalls[0] - overalls[1]), 1) if len(overalls) >= 2 else 0

        # S3 L3 v2 — qualitative winner_evidence describing the GENUINE winner
        # (price provenance + signal strength). Reasons only, no coefficients/
        # caps/percentages (no_backend_internals_in_reveals).
        winner_evidence: List[str] = []
        if len(products_data) == 2:
            winner_evidence = build_winner_evidence(
                products_data, result_products, winner_index, category,
            )

        # M20 #103 — label by EFFECT, not by presence. Precedence:
        # personalized (explicit +/-30% prefs moved weights) > behavioral >
        # cohort > category_weighted. A profile that moved nothing is NOT
        # "behavioral", and an explicit preference is never shadowed by an
        # inferred profile that did nothing.
        if label_by_effect:
            if prefs_moved:
                scoring_method = "personalized"
            elif behavioral_moved:
                scoring_method = "behavioral"
            elif cohort_applied:
                scoring_method = "cohort"
            else:
                scoring_method = "category_weighted"
        elif behavior_profile or session_signals:
            scoring_method = "behavioral"
        elif preferences:
            scoring_method = "personalized"
        elif cohort_applied:
            scoring_method = "cohort"
        else:
            scoring_method = "category_weighted"

        # Build price tier metadata
        price_tiers_map = {}
        price_tiers_by_index = {}
        for i, product in enumerate(products_data):
            name = f"{product.get('brand', '')} {product.get('name', '')}".strip()
            tier = price_tiers[i] if i < len(price_tiers) else "mid"
            price_tiers_map[name] = tier
            # M20 #102 — index-keyed mirror. `price_tiers_map` is keyed on
            # brand+name, so any consumer holding only `name` (both value-badge
            # call sites did) misses every lookup and silently gets "mid".
            # An index key cannot mismatch. `price_tiers` kept unchanged for BC.
            price_tiers_by_index[f"product_{i}"] = tier

        # Compute dimension winners.
        # CR-DELTA-CORRECTNESS-07(a) — spell each product the SAME way the
        # display side does (`structured_comparison_service._display_product_names`,
        # which every `compute_tradeoff_pairs` call site passes as `product_names`).
        # M21-W3 `7fb0b0d4` moved the display half onto `dedup_brand_name` and
        # left this half raw, so `info["winner"]` never matched a brand-prefixed
        # name and `compute_tradeoff_pairs` returned [] (blank `key_tradeoff`).
        # `str(x or "")` (ruling R4): a direct caller passing a non-str brand/name
        # must not raise here where the raw f-string did not.
        from app.services.text_sanitize import dedup_brand_name
        product_names = [
            dedup_brand_name(str(p.get('brand') or ''), str(p.get('name') or ''))
            for p in products_data
        ]
        result_so_far = {"scores": result_products}
        dimension_winners = self.compute_dimension_winners(result_so_far, product_names, category)

        result = {
            "scores": result_products,
            "winner_index": winner_index,
            "win_margin": win_margin,
            "scoring_method": scoring_method,
            "price_tiers": price_tiers_map,
            "price_tiers_by_index": price_tiers_by_index,
            "is_cross_tier": is_cross_tier,
            "dimension_winners": dimension_winners,
            # M20 #102 — the canonicalized category, so a consumer can resolve
            # this result's dimension keys without re-deriving the category.
            # Makes the value badge a pure function of `scoring_result`.
            "category": category,
            "category_weights": dict(CATEGORY_DIMENSION_WEIGHTS.get(category, CATEGORY_DIMENSION_WEIGHTS["other"])),
            # S3 L3 v2 — qualitative reasons describing the GENUINE winner
            # (price provenance + signal strength). Surfaced in scoring_v2 by L3.4.
            "winner_evidence": winner_evidence,
        }
        if basis is not None:
            # INC-PCT1: the stamp (raw or per_ml) only with the switch on; OFF: no key at all
            result["price_basis"] = basis
            if per_ml:
                _pct1_log_basis(basis)
            # PCT-F1 (ENABLE_VERDICT_PRICE_FACTS, default OFF): read ONCE here and only with the stamp; the
            # facts ride on the result as price_facts and the summary follows that key. A fault inside logs
            # ONE WARNING with the exception type only and stamps nothing.
            if verdict_price_facts_enabled():
                try:
                    facts, reason = pair_price_facts(products_data, basis)
                except Exception as exc:  # noqa: BLE001 -- no facts: the result as with the switch off
                    logger.warning("PRICE_FACTS skipped type=%s", type(exc).__name__)
                else:
                    if facts is not None:
                        result["price_facts"] = facts
                        logger.info("PRICE_FACTS mode=%s", facts["mode"])
                    else:
                        logger.info("PRICE_FACTS none reason=%s", reason)
        return result

    def _compute_weights(self, preferences: Optional[Dict[str, Any]], category: str = "other") -> Dict[str, float]:
        """Compute scoring weights from category defaults + user preferences."""
        if category not in CATEGORY_DIMENSION_WEIGHTS:
            category = "other"
        base_weights = CATEGORY_DIMENSION_WEIGHTS[category]
        weights = dict(base_weights)

        if not preferences:
            # S3 L3 v2 (b) lever 2 — apply the value-weight scale on the anon path too.
            return _scale_value_weight(weights, category)

        # Apply category-specific priority adjustments (stack for multiple priorities)
        cat_priority_adj = CATEGORY_PRIORITY_ADJUSTMENTS.get(category, {})
        for priority in preferences.get("priorities", []):
            adjustments = cat_priority_adj.get(priority, {})
            for dim, delta in adjustments.items():
                if dim in weights:
                    weights[dim] = weights[dim] + delta

        # Apply category-specific budget adjustment
        budget = preferences.get("budget", "mid")
        cat_budget_adj = CATEGORY_BUDGET_ADJUSTMENTS.get(category, {})
        budget_adj = cat_budget_adj.get(budget, {})
        for dim, delta in budget_adj.items():
            if dim in weights:
                weights[dim] = weights[dim] + delta

        # Cap each dimension's shift to +/-30% of its CATEGORY weight
        for dim in weights:
            cat_default = base_weights.get(dim, 0)
            max_val = cat_default * (1 + MAX_WEIGHT_SHIFT_RATIO)
            min_val = cat_default * (1 - MAX_WEIGHT_SHIFT_RATIO)
            weights[dim] = max(0.0, min(max_val, max(min_val, weights[dim])))

        # Renormalize to sum to 1.0
        total = sum(weights.values())
        if total > 0:
            weights = {k: v / total for k, v in weights.items()}
        else:
            n = len(weights)
            weights = {k: 1.0 / n for k in weights}

        # S3 L3 v2 (b) lever 2 — apply the value-weight scale (hatched, default no-op).
        return _scale_value_weight(weights, category)

    @staticmethod
    def _detect_price_tier(price_bhd: float, category: str = "other", *, comparison_prices=None) -> str:
        """Bundle C § 3b/3e/3f — thin shim that delegates to the module-level
        function so existing one-arg callers (legacy unit tests) keep working
        and new callers can pass a category for per-category breakpoints."""
        return _detect_price_tier(price_bhd, category, comparison_prices=comparison_prices)

    @staticmethod
    def _is_cross_tier(tiers: List[str]) -> bool:
        return len(set(tiers)) > 1

    def _compute_raw_scores(
        self, product: Dict[str, Any], category: str, per_ml_size: Optional[int] = None
    ) -> Dict[str, Any]:
        """Compute raw (un-normalized) signal scores for a product.

        Extracts 5 universal signals: price, spec, review, reliability, popularity.
        These are then mapped to category-specific dimensions in _normalize_scores.

        INC-PCT1: `per_ml_size` (an int, per-ml mode of compute_scores only) adds
        price_cmp = price_raw / per_ml_size for the price ranking and scores the bottle
        volume as a plain present spec field; None: unchanged.
        """
        scores: Dict[str, Any] = {}

        # Price signal (raw: actual price amount, lower = better)
        price_data = product.get("price")
        if price_data and isinstance(price_data, dict) and price_data.get("amount"):
            try:
                scores["price_raw"] = float(price_data["amount"])
            except (ValueError, TypeError):
                scores["price_raw"] = None
                scores["_price_missing"] = True
        else:
            scores["price_raw"] = None
            scores["_price_missing"] = True
        # INC-PCT1: per-ml mode ranks the price per ml (price_cmp); price_raw stays the bottle
        # price (price tiers, cross-tier, the value badge's tier and budget fit read it). The division
        # is in Decimal so equal per-ml prices give equal floats (a float division split a true per-ml
        # tie 100 / 30 by noise at size ratios such as 90 / 100: the fix round of the adversary's M1).
        if per_ml_size is not None and isinstance(scores["price_raw"], float) and scores["price_raw"] > 0:
            from decimal import Decimal

            scores["price_cmp"] = float(Decimal(str(scores["price_raw"])) / per_ml_size)

        # Spec signal (raw: category-specific aggregate)
        # B0-A v2.1: _score_specs may return None when scored_fields == 0
        # (zero coverage). Handle that path identically to the missing-
        # specs-dict path so dim-level aggregation propagates the missing
        # flag and the flag-aware tie guard fires uniformly.
        specs = product.get("specs")
        if specs and isinstance(specs, dict):
            # INC-PCT1 (Q3): per-ml mode scores the bottle volume as a plain present field in both
            # spec scorers (no size merit on top of the per-ml price); None: the calls as before.
            spec_kw = {} if per_ml_size is None else {"volume_merit": False}
            spec_score = self._score_specs(specs, category, **spec_kw)
            scores["spec_raw"] = spec_score
            if spec_score is None:
                scores["_spec_missing"] = True
            elif _spec_field_norm_enabled():
                # M26 #100 — stash the per-field tuple so _normalize_scores
                # (where the PAIR is visible) can recompute spec_raw
                # pair-relatively. Additive private key; nothing reads it when
                # the flag is OFF, and _score_specs_fields returns None on
                # exactly the same zero-coverage condition as _score_specs.
                scores["_spec_fields"] = self._score_specs_fields(specs, category, **spec_kw)  # INC-PCT1
        else:
            scores["spec_raw"] = None
            scores["_spec_missing"] = True

        # F4.1 (#16) — capture the REAL longevity-hours signal so the fragrance/
        # makeup longevity_score dim can be reconciled to it (the dim is sourced
        # from a generic spec/review composite that ignores the actual longevity
        # value, which let a shorter-lasting product win the longevity dim).
        # _extract_hours is qualitative-aware ("all day"->~10h, "weak"->2h).
        scores["_longevity_hours"] = None
        if specs and isinstance(specs, dict):
            lv = specs.get("longevity") or specs.get("longevity_hours") or specs.get("long_lasting")
            hrs = _extract_hours(lv)
            if hrs is not None:
                scores["_longevity_hours"] = hrs

        # Review signal (raw: rating out of 5)
        rating = product.get("rating")
        if rating is not None:
            try:
                scores["review_raw"] = float(rating)
            except (ValueError, TypeError):
                scores["review_raw"] = None
                scores["_review_missing"] = True
        else:
            scores["review_raw"] = None
            scores["_review_missing"] = True

        # Reliability signal (from fact_check)
        # B0-A v2: _score_reliability may return None when fact_check has
        # zero populated buckets — handle that path identically to the
        # missing-fact_check path (set _reliability_missing flag so
        # downstream dim-level aggregation correctly omits the dim).
        fact_check = product.get("fact_check")
        if fact_check and isinstance(fact_check, dict):
            reliability_score = self._score_reliability(fact_check)
            scores["reliability_raw"] = reliability_score
            if reliability_score is None:
                scores["_reliability_missing"] = True
        else:
            scores["reliability_raw"] = None
            scores["_reliability_missing"] = True

        # Popularity signal (from review_count + source_ratings count)
        scores["popularity_raw"] = self._score_popularity(product)
        if scores["popularity_raw"] is None:
            scores["_popularity_missing"] = True

        # Bundle C § 2a — additionally emit per-dim scores under their
        # category-specific dim keys (e.g. performance_score for electronics)
        # so consumers can read dim-level signal availability directly off
        # _compute_raw_scores without descending through _normalize_*. When
        # ENABLE_BUNDLE_C_SCORING=true AND a raw signal is missing, the
        # per-dim value propagates as None (the missing-data floor of 50
        # is killed). When the flag is OFF, legacy MISSING_SCORE injection
        # preserves backward-compat for existing breakdown consumers.
        dim_map = self._DIMENSION_SIGNAL_MAP.get(
            category, self._DIMENSION_SIGNAL_MAP["other"]
        )
        flag_on = _bundle_c_scoring_enabled()
        signal_to_raw_key = {
            "spec": "spec_raw",
            "spec_secondary": "spec_raw",  # spec_secondary blends spec+review; raw availability tracks spec
            "review": "review_raw",
            "reliability": "reliability_raw",
            "popularity": "popularity_raw",
            "value": None,  # value dim derives from price+spec — see below
        }
        for dim_name, signal_kind in dim_map.items():
            raw_key = signal_to_raw_key.get(signal_kind)
            if signal_kind == "value":
                # value dim requires BOTH a price AND a spec signal. Either
                # missing => dim missing under flag-on.
                missing = scores.get("price_raw") is None or scores.get("spec_raw") is None
            else:
                missing = raw_key is None or scores.get(raw_key) is None
            if missing:
                scores[dim_name] = None if flag_on else MISSING_SCORE
            else:
                # Populated signal — surface a numeric value so downstream
                # consumers see a non-None number. Exact normalization to
                # 0-100 happens in _normalize_scores; here we expose the
                # raw signal so test assertions (`is numeric, not None`)
                # hold without prejudicing the dim-level math.
                if signal_kind == "value":
                    # Synthesize a placeholder from spec_raw — the real
                    # value formula runs later in _normalize_scores.
                    scores[dim_name] = float(scores["spec_raw"])
                else:
                    scores[dim_name] = float(scores[raw_key])

        return scores

    def _score_specs(
        self, specs: Dict[str, Any], category: str, volume_merit: bool = True  # INC-PCT1 (Q3)
    ) -> Optional[float]:
        """Score specs on a 0-1 scale based on category-specific logic.

        B0-A v2.1 site #4: return None when scored_fields == 0 (zero
        coverage: empty specs dict OR all fields are 'N/A'/empty). Pre-
        v2.1 returned 0.0 which downstream `_normalize_dimension` then
        compared with `max_val == min_val == 0` — the v2 guard caught
        that case but it was fragile (e.g. partial-coverage equal-
        average scenarios still leaked at non-zero). Killing the 0.0
        default at the source means downstream sees None directly, sets
        `_spec_missing=True`, and the flag-aware tie guard fires
        uniformly.
        """
        schema_key = category if category in CATEGORY_SPEC_SCHEMAS else "other"
        # S2 I2.4 — strip verdict-awareness-only keys (e.g. heat_stability) so
        # they never affect coverage_ratio or the per-field tally. Keeps
        # deterministic scoring byte-identical to pre-S2 (design §4).
        schema_fields = [
            f for f in CATEGORY_SPEC_SCHEMAS[schema_key]
            if f not in NON_SCORING_SPEC_KEYS
        ]

        higher = HIGHER_IS_BETTER_BY_CATEGORY.get(category, set())
        if not volume_merit:
            # INC-PCT1 (Q3): per-ml mode; a populated volume counts as present (legacy sum)
            higher = higher - {"volume"}
        lower = LOWER_IS_BETTER_BY_CATEGORY.get(category, set())

        total_score = 0.0
        scored_fields = 0

        for field in schema_fields:
            value = specs.get(field)
            if not value or value == "N/A":
                continue

            numeric = self._extract_number(str(value))
            if numeric is not None:
                if field in higher:
                    total_score += numeric
                    scored_fields += 1
                elif field in lower:
                    total_score -= numeric
                    scored_fields += 1
                else:
                    total_score += 1
                    scored_fields += 1
            else:
                total_score += 1
                scored_fields += 1

        if scored_fields == 0:
            return None  # B0-A v2.1: was `return 0.0` — phantom-tie source.

        total_fields = len(schema_fields)
        coverage_ratio = scored_fields / total_fields if total_fields > 0 else 0
        min_coverage = CATEGORY_MIN_COVERAGE.get(schema_key, 0.3)
        if coverage_ratio < min_coverage:
            penalty_factor = 0.5 + coverage_ratio
            return (total_score / scored_fields) * penalty_factor

        return total_score / scored_fields

    def _score_specs_fields(
        self, specs: Dict[str, Any], category: str, volume_merit: bool = True  # INC-PCT1 (Q3)
    ) -> Optional[Tuple[Dict[str, float], int, int]]:
        """M26 #100 — per-field signed numerics for pair-relative spec scoring.

        Returns ({field: signed_numeric}, scored_fields, total_fields), reusing
        _score_specs' schema/direction selection verbatim: higher-is-better
        fields carry +magnitude, lower-is-better carry -magnitude (so the pair
        min-max always runs higher_better=True), and neutral/non-numeric
        populated fields carry the same presence credit of 1.0 the legacy sum
        uses (`total_score += 1`) — both sides populated ties at 0.5, one side
        populated is a genuine 1.0 vs 0.0 advantage. Returns None on exactly
        the same zero-coverage condition as _score_specs (the B0-A v2.1
        guard), so `spec_raw is None` and `_spec_fields is None` agree.
        """
        schema_key = category if category in CATEGORY_SPEC_SCHEMAS else "other"
        schema_fields = [
            f for f in CATEGORY_SPEC_SCHEMAS[schema_key]
            if f not in NON_SCORING_SPEC_KEYS
        ]

        higher = HIGHER_IS_BETTER_BY_CATEGORY.get(category, set())
        if not volume_merit:
            # INC-PCT1 (Q3): per-ml mode; a populated volume takes the presence credit (per-field map)
            higher = higher - {"volume"}
        lower = LOWER_IS_BETTER_BY_CATEGORY.get(category, set())

        field_values: Dict[str, float] = {}
        scored_fields = 0
        for field in schema_fields:
            value = specs.get(field)
            if not value or value == "N/A":
                continue
            numeric = self._extract_number(str(value))
            if numeric is not None and field in higher:
                field_values[field] = numeric
            elif numeric is not None and field in lower:
                field_values[field] = -numeric
            else:
                field_values[field] = 1.0  # presence credit (legacy `+= 1`)
            scored_fields += 1

        if scored_fields == 0:
            return None

        return field_values, scored_fields, len(schema_fields)

    def _apply_spec_field_normalization(self, raw_scores: List[Dict[str, Any]]) -> None:
        """M26 #100 (flag ON only) — recompute each product's `spec_raw` as a
        pair-relative, per-field-normalized score, in place.

        For each field populated on at least one product:
          * populated on ALL sides — pair min-max via _magnitude_aware_ratio
            (equal values short-circuit to 0.5 before the helper, per its
            hi > lo contract), EXCEPT a >=10x magnitude gap on the same field,
            which is a unit/notation artifact (mAh vs hours) and ties at 0.5;
          * populated on a strict subset — the holders min-max among
            themselves (a single holder scores 1.0), absent sides score 0.0
            for that field: presence is a genuine advantage, and missing
            fields DILUTE the mean instead of concentrating it.

        Each product's score is the mean over the UNION of populated fields,
        then discounted by coverage with TOTAL schema fields as the divisor
        basis: `mean * (0.5 + scored_fields / total_fields)` — the
        PO-rubric-02 half. `spec_raw` stays a single Optional[float], so every
        downstream consumer (_normalize_dimension, spec/spec_secondary, the
        value formula, the tied-spec collapse) is untouched in shape; products
        with `spec_raw is None` keep the missing path unchanged.
        """
        entries = []
        for idx, rs in enumerate(raw_scores):
            stash = rs.get("_spec_fields")
            if (
                isinstance(stash, tuple) and len(stash) == 3
                and isinstance(stash[0], dict) and stash[0]
            ):
                entries.append((idx, stash[0], stash[1], stash[2]))
        if not entries:
            return

        union_fields = set()
        for _, field_map, _, _ in entries:
            union_fields.update(field_map.keys())
        if not union_fields:
            return

        holders_by_field = {
            field: [fm[field] for _, fm, _, _ in entries if field in fm]
            for field in union_fields
        }

        for idx, field_map, scored_fields, total_fields in entries:
            acc = 0.0
            ratios: Dict[str, float] = {}
            for field in union_fields:
                if field not in field_map:
                    continue  # absent here → contributes 0.0 to the mean
                holders = holders_by_field[field]
                if len(holders) == 1:
                    ratio = 1.0  # present on this side only — genuine advantage
                else:
                    lo, hi = min(holders), max(holders)
                    lo_mag, hi_mag = min(abs(lo), abs(hi)), max(abs(lo), abs(hi))
                    if hi == lo:
                        ratio = 0.5  # short-circuit before _magnitude_aware_ratio
                    elif (
                        lo_mag > 0
                        and hi_mag / lo_mag >= _SPEC_FIELD_UNIT_MISMATCH_RATIO
                    ):
                        ratio = 0.5  # same-field unit/notation artifact → tie
                    else:
                        ratio = _magnitude_aware_ratio(
                            field_map[field], lo, hi, higher_better=True
                        )
                ratios[field] = ratio
                acc += ratio
            mean = acc / len(union_fields)
            coverage_ratio = (
                scored_fields / total_fields if total_fields > 0 else 0.0
            )
            raw_scores[idx]["spec_raw"] = mean * (0.5 + coverage_ratio)
            raw_scores[idx]["_spec_field_ratios"] = ratios

    def _score_reliability(self, fact_check: Dict[str, Any]) -> Optional[float]:
        """Score reliability from fact_check data on 0-1 scale.

        B0-A v2 fix (2026-06-08): return None when fact_check has zero
        populated buckets so downstream MISSING_SCORE propagation +
        silent dim omission fire. Pre-v2 constant 0.5 default was the
        phantom (30,30) literal source surfaced by the 24-query bias
        re-run (B0-D root-cause investigation).
        """
        # Coerce None-valued bucket entries to 0 so `total` math is safe.
        verified = fact_check.get("specs_verified") or 0
        likely = fact_check.get("specs_likely") or 0
        flagged = fact_check.get("specs_flagged") or 0
        unverified = fact_check.get("specs_unverified") or 0
        total = verified + likely + flagged + unverified

        if total == 0:
            return None  # B0-A v2: was `return 0.5` — phantom (30,30) source.

        # W4-7 Part A (ENABLE_RELIABILITY_UNCHECKED_ABSENCE, coupled to
        # ENABLE_MISSING_DIM_RENORM): an all-unverified fact-check checked
        # nothing -> ABSENCE, exactly like the empty case. Flag OFF: skipped.
        if reliability_unchecked_absence_enabled() and verified + likely + flagged == 0:
            return None

        score = (verified * 1.0 + likely * 0.7 + unverified * 0.3 + flagged * 0.0) / total

        if fact_check.get("price_verified"):
            score = min(1.0, score + 0.1)

        if fact_check.get("review_sentiment_consistent") is True:
            score = min(1.0, score + 0.05)
        elif fact_check.get("review_sentiment_consistent") is False:
            score = max(0.0, score - 0.1)

        return score

    def _score_popularity(self, product: Dict[str, Any]) -> Optional[float]:
        """Score popularity from review_count and source_ratings."""
        review_count = product.get("review_count")
        reviews_data = product.get("reviews")
        source_count = 0

        if reviews_data and isinstance(reviews_data, dict):
            source_ratings = reviews_data.get("source_ratings", [])
            if isinstance(source_ratings, list):
                source_count = len(source_ratings)

        if review_count is None and source_count == 0:
            return None

        count = 0
        if review_count is not None:
            try:
                count = int(review_count)
            except (ValueError, TypeError):
                count = 0

        import math
        if count > 0:
            count_score = min(1.0, math.log10(count) / 3.0)
        else:
            count_score = 0.0

        source_bonus = min(0.2, source_count * 0.05)

        return min(1.0, count_score + source_bonus)

    # ---- Dimension mapping: raw signals → category-specific dimension keys ----
    # Each category maps its 6 dimensions to one of the 5 raw signals.
    # "value"-type dims use the tier-aware value formula (spec+price combo).
    # "spec"-type dims use spec_raw, "review"-type use review_raw, etc.

    _DIMENSION_SIGNAL_MAP = {
        "electronics": {
            "performance_score": "spec", "value_score": "value",
            "build_quality_score": "reliability", "feature_score": "spec_secondary",
            "ecosystem_score": "popularity", "futureproof_score": "review",
        },
        "grocery": {
            "nutrition_score": "spec", "ingredient_score": "reliability",
            "taste_score": "review", "serving_value_score": "value",
            "dietary_score": "spec_secondary", "availability_score": "popularity",
        },
        "supplements": {
            "efficacy_score": "spec", "safety_score": "reliability",
            "dosage_score": "spec_secondary", "serving_value_score": "value",
            "form_score": "review", "trust_score": "popularity",
        },
        "makeup": {
            "shade_score": "spec", "longevity_score": "review",
            "skin_compat_score": "reliability", "finish_score": "spec_secondary",
            "ingredient_safety_score": "popularity", "perf_value_score": "value",
        },
        "skincare": {
            "actives_score": "spec", "evidence_score": "reliability",
            "skin_compat_score": "review", "formulation_score": "spec_secondary",
            "sensory_score": "popularity", "results_value_score": "value",
        },
        "haircare": {
            "hair_match_score": "spec", "results_score": "review",
            "ingredient_score": "reliability", "scent_score": "spec_secondary",
            "multi_value_score": "value", "scalp_score": "popularity",
        },
        "fragrances": {
            "character_score": "spec", "longevity_score": "spec_secondary",
            "projection_score": "review", "versatility_score": "reliability",
            "wear_value_score": "value", "presentation_score": "popularity",
        },
        "fashion": {
            "craft_score": "spec", "fit_score": "review",
            "style_score": "popularity", "durability_score": "reliability",
            "heritage_score": "spec_secondary", "cpw_score": "value",
        },
        "other": {
            "function_score": "spec", "build_score": "reliability",
            "review_score": "review", "value_score": "value",
            "reliability_score": "spec_secondary", "feature_match_score": "popularity",
        },
    }

    def _normalize_scores(
        self,
        raw_scores: List[Dict[str, Any]],
        products_data: List[Dict[str, Any]],
        category: str = "other",
        preferences: Optional[Dict[str, Any]] = None,
    ):
        """Normalize raw scores to category-specific dimensions on 0-100 scale.

        Bundle C § 4a: `preferences` is threaded through so the value-formula
        can apply priority-driven coefficients via _compute_value_score.

        Returns (normalized, price_tiers, is_cross_tier_flag) tuple.
        """
        if category not in CATEGORY_DIMENSIONS:
            category = "other"

        # Detect price tiers for value score — Bundle C § 3e: pass category
        # so per-category breakpoints apply (electronics 100/400/800/2000/inf
        # vs. supplements 11/30/60/inf, etc.). A.5.5 will wire comparison_prices
        # for the 'other' geometric-mean sub-scale.
        price_tiers = []
        for rs in raw_scores:
            price = rs.get("price_raw")
            if price is not None and price > 0:
                price_tiers.append(self._detect_price_tier(price, category))
            else:
                price_tiers.append("mid")
        is_cross_tier_flag = self._is_cross_tier(price_tiers)

        # M26 #100 — pair-relative per-field spec normalization (default OFF).
        # Must run BEFORE spec_raw is consumed below; flag OFF leaves the
        # legacy raw-magnitude spec_raw byte-identical.
        if _spec_field_norm_enabled():
            self._apply_spec_field_normalization(raw_scores)

        # Compute intermediate normalized signals
        price_scores = [self._normalize_price(raw_scores, i) for i in range(len(raw_scores))]
        spec_scores = [self._normalize_dimension(raw_scores, i, "spec_raw", higher_better=True) for i in range(len(raw_scores))]
        review_scores = [self._normalize_review(raw_scores, i) for i in range(len(raw_scores))]
        reliability_scores = [self._normalize_direct(raw_scores, i, "reliability_raw") for i in range(len(raw_scores))]
        popularity_scores = [self._normalize_direct(raw_scores, i, "popularity_raw") for i in range(len(raw_scores))]

        # B0-A v2.1 site #3 — collapse tied non-MISSING reliability/popularity
        # scores to MISSING_SCORE. _normalize_direct writes the raw value
        # multiplied by 100 directly into the dim breakdown, bypassing the
        # _normalize_dimension flag-aware tie guard. When BOTH products land
        # on the same numeric (e.g. both reliability_raw=0.3 → 30.0), it's
        # a phantom from sparse-coverage fact_check averaging — NEVER a
        # genuine signal tie per B0-D's 24-query bias matrix evidence
        # (ZERO genuine non-MISSING ties observed across the corpus).
        # Collapse to MISSING_SCORE so downstream silent dim omission
        # (build_dimensions_v2 § A.4.9) fires uniformly.
        # W4-6a T (ENABLE_TIE_IS_NOT_MISSING): a tie on DENSE evidence is a real
        # tie and is kept; the collapse fires only when the signal is sparse on
        # every product. Flag OFF the first branch is never taken.
        tie_gate = _tie_is_not_missing_enabled()
        ties_kept: List[str] = []
        ties_collapsed_sparse: List[str] = []
        if (
            len(reliability_scores) >= 2
            and len(set(reliability_scores)) == 1
            and reliability_scores[0] != MISSING_SCORE
            and tie_gate
            and not all(_reliability_sparse(p) for p in products_data)
        ):
            ties_kept.append("reliability")
        elif (
            len(reliability_scores) >= 2
            and len(set(reliability_scores)) == 1
            and reliability_scores[0] != MISSING_SCORE
        ):
            if tie_gate:
                ties_collapsed_sparse.append("reliability")
            reliability_scores = [MISSING_SCORE] * len(reliability_scores)
            for rs in raw_scores:
                rs["_reliability_missing"] = True
        if (
            len(popularity_scores) >= 2
            and len(set(popularity_scores)) == 1
            and popularity_scores[0] != MISSING_SCORE
            and tie_gate
            and not all(_popularity_sparse(p) for p in products_data)
        ):
            ties_kept.append("popularity")
        elif (
            len(popularity_scores) >= 2
            and len(set(popularity_scores)) == 1
            and popularity_scores[0] != MISSING_SCORE
        ):
            if tie_gate:
                ties_collapsed_sparse.append("popularity")
            popularity_scores = [MISSING_SCORE] * len(popularity_scores)
            for rs in raw_scores:
                rs["_popularity_missing"] = True
        # B0-A v2.2 — extend the v2.1 array-level collapse to spec_scores.
        # _normalize_dimension's flag-aware tie guard only fires when both
        # sides have `_spec_missing=True` set on raw_scores; partial-coverage
        # extraction (both products have 1-2 spec fields populated that
        # average to the same value) yields matching non-zero spec_raw
        # WITHOUT setting _spec_missing → flag check passes → falls through
        # to `return 70.0` genuine-tie branch. Phase 2 live verification
        # (B0-D 24-query Q02 fashion/Q03 other/Q17 fashion) surfaced 3
        # residual (70,70) phantoms via this exact path. Same array-level
        # collapse semantic as reliability/popularity above: B0-D corpus
        # evidence shows zero genuine non-MISSING ties → tied-non-MISSING
        # === phantom. spec_secondary_scores below benefit transitively
        # since they're computed from the post-collapse spec_scores.
        if (
            len(spec_scores) >= 2
            and len(set(spec_scores)) == 1
            and spec_scores[0] != MISSING_SCORE
            and tie_gate
            and not all(_spec_sparse(p, category) for p in products_data)
        ):
            ties_kept.append("spec")
        elif (
            len(spec_scores) >= 2
            and len(set(spec_scores)) == 1
            and spec_scores[0] != MISSING_SCORE
        ):
            if tie_gate:
                ties_collapsed_sparse.append("spec")
            spec_scores = [MISSING_SCORE] * len(spec_scores)
            for rs in raw_scores:
                rs["_spec_missing"] = True
        if ties_kept:
            logger.info(
                "[scoring] W4-6a tie kept: signals=%s category=%s",
                ",".join(ties_kept), category,
            )
        if ties_collapsed_sparse:
            logger.info(
                "[scoring] W4-6a tie collapsed (sparse): signals=%s category=%s",
                ",".join(ties_collapsed_sparse), category,
            )

        # Compute spec_secondary: blended spec and review for variety.
        # S3 L3 v2 [gate finding B — THIRD site] — gate missingness on the
        # EXPLICIT per-product `_spec_missing` / `_review_missing` flags, NOT
        # `== MISSING_SCORE` value-equality. A genuine 2.5★ rating normalizes
        # to EXACTLY 50.0 (== the sentinel) via _normalize_review's
        # `(rating-1)/4*80+20` band — value-equality dropped it as absent so the
        # spec_secondary dim fell back to spec-only (review contribution lost)
        # AND would later be mis-flagged missing. The flags are set whenever the
        # underlying raw signal is None (the only true missing path) plus the
        # array-collapse guards above, so they are the source of truth.
        spec_secondary_scores = []
        for i in range(len(raw_scores)):
            s = spec_scores[i]
            r = review_scores[i]
            s_missing = bool(raw_scores[i].get("_spec_missing"))
            r_missing = bool(raw_scores[i].get("_review_missing"))
            if s_missing and r_missing:
                spec_secondary_scores.append(MISSING_SCORE)
            elif s_missing:
                spec_secondary_scores.append(r)
            elif r_missing:
                spec_secondary_scores.append(s)
            else:
                spec_secondary_scores.append(round(s * 0.6 + r * 0.4, 1))

        # Value scores (tier-aware + Bundle C § 4a priority-driven coefficients).
        # `preferences.priorities` (first-match) selects the coefficient pair
        # from VALUE_FORMULA_BY_PRIORITY. When preferences is None, falls
        # back to the legacy default (0.60 spec / 0.40 price) → identical
        # output to pre-A.6.1 behavior.
        priorities = (preferences or {}).get("priorities") if preferences else None
        # S3 L3 v2 [gate re-review — B value-score site] thread the authoritative
        # per-product `_spec_missing`/`_price_missing` flags so a real spec/price
        # that normalizes to EXACTLY 50.0 (== MISSING_SCORE) is BLENDED, not
        # dropped as a phantom gap. The flags reflect the array-collapse guards
        # above (spec) + the raw-None paths in _compute_raw_scores (spec/price).
        value_scores = [
            self._compute_value_score(
                spec_scores[i], price_scores[i], price_tiers[i],
                is_cross_tier_flag, priorities=priorities,
                spec_missing=bool(raw_scores[i].get("_spec_missing")),
                price_missing=bool(raw_scores[i].get("_price_missing")),
            )
            for i in range(len(raw_scores))
        ]

        signal_arrays = {
            "price": price_scores,
            "spec": spec_scores,
            "review": review_scores,
            "reliability": reliability_scores,
            "popularity": popularity_scores,
            "spec_secondary": spec_secondary_scores,
            "value": value_scores,
        }

        # Map signals to category-specific dimension keys
        dim_signal_map = self._DIMENSION_SIGNAL_MAP.get(category, self._DIMENSION_SIGNAL_MAP["other"])
        dims = CATEGORY_DIMENSIONS[category]

        normalized = []
        for i in range(len(raw_scores)):
            scores = {}
            for dim in dims:
                signal = dim_signal_map.get(dim, "spec")
                scores[dim] = signal_arrays[signal][i]

                # S3 L3 v2 [gate finding B] — mark the dim missing from the
                # SOURCE-SIGNAL missing flags, NOT `== MISSING_SCORE` value-
                # equality. A legitimately computed 50.0 (rating 2.5★ →
                # _normalize_review=50.0; reliability/popularity 0.5 →
                # _normalize_direct=50.0) is a REAL score, not the sentinel —
                # value-equality flagged it missing → the dim got SUPPRESSED in
                # build_dimensions_v2 while the ratings were on screen. The
                # per-signal `_<sig>_missing` flags (set during signal
                # normalization + the array-collapse guards) are the source of
                # truth for missingness.
                if _signal_missing_for(raw_scores[i], signal):
                    raw_scores[i][f"_{dim}_missing"] = True

            normalized.append(scores)

        # F4.1 (#16) — reconcile the longevity_score dim ORDERING with the real
        # longevity-hours signal. The dim is sourced from a generic spec/review
        # composite that ignores the actual longevity value, so a shorter-lasting
        # product could win the longevity dim (prod: Ombre '5-6h' 78.9 beat
        # Tobacco 'all day' 69.5 — a contradiction the verdict's key_tradeoff +
        # reviews flagged). When BOTH products carry a clear, meaningfully-
        # different hours signal AND the computed longevity_scores DISAGREE with
        # the hours order, re-assign the two scores in hours-order. This fixes the
        # WINNER without inventing new magnitudes (eval-safe: same composite
        # values, only their product assignment is corrected when contradicted).
        # Scoped to the exactly-two-product compare with a `longevity_score` dim.
        if (
            "longevity_score" in CATEGORY_DIMENSIONS.get(category, [])
            and len(normalized) == 2
        ):
            h0 = raw_scores[0].get("_longevity_hours")
            h1 = raw_scores[1].get("_longevity_hours")
            s0 = normalized[0].get("longevity_score")
            s1 = normalized[1].get("longevity_score")
            if (
                isinstance(h0, (int, float)) and isinstance(h1, (int, float))
                and isinstance(s0, (int, float)) and isinstance(s1, (int, float))
                and s0 != MISSING_SCORE and s1 != MISSING_SCORE
                # meaningful hours gap (>=1h) so a 7 vs 7.5h rounding never flips
                and abs(h0 - h1) >= 1.0
            ):
                hours_leader = 0 if h0 > h1 else 1
                # strict `>`: an exact computed tie (s0 == s1) needs no swap (it
                # would be a no-op anyway), and never let a tie count as p0 leading.
                score_leader = 0 if s0 > s1 else 1
                if hours_leader != score_leader:
                    # Contradiction — assign the HIGHER score to the longer-
                    # lasting product (swap the two values).
                    normalized[0]["longevity_score"] = s1
                    normalized[1]["longevity_score"] = s0

        return normalized, price_tiers, is_cross_tier_flag

    def _normalize_price(self, raw_scores: List[Dict], idx: int) -> float:
        """Normalize price score: lower price = higher score."""
        # INC-PCT1: the per-ml price (price_cmp, per-ml mode only) ranks only when EVERY entry
        # carries one; else price_raw exactly as before.
        key = "price_cmp" if raw_scores and all(rs.get("price_cmp") is not None for rs in raw_scores) else "price_raw"
        prices = []
        for rs in raw_scores:
            p = rs.get(key)
            if p is not None:
                prices.append(p)

        current = raw_scores[idx].get(key)
        if current is None or not prices:
            return MISSING_SCORE

        max_price = max(prices)
        if max_price == 0:
            return MISSING_SCORE

        min_price = min(prices)
        if max_price == min_price:
            return 75.0

        ratio = (current - min_price) / (max_price - min_price)
        return round(100 - ratio * 70, 1)

    def _normalize_dimension(
        self, raw_scores: List[Dict], idx: int, key: str, higher_better: bool = True
    ) -> float:
        """Normalize a dimension score relative to competitors.

        B0-A BUG #2 fix (2026-06-08): when all raw signals are zero (no
        spec data was extracted across any product), return MISSING_SCORE
        so the downstream silent-omission path (build_dimensions_v2 §
        A.4.9) drops the dim rather than surfacing a phantom 70.0/70.0
        tie pair. The legacy `return 70.0` here was an unfinished
        placeholder — for genuine non-zero ties it represented a "draw",
        but the same path triggered for missing-signal cases (both
        `_score_specs` returning 0.0), producing the
        `('craft', 70.0, 70.0)`, `('durability', 30.0, 30.0)` literals
        seen in the 24-query bias audit.
        """
        values = []
        for rs in raw_scores:
            v = rs.get(key)
            if v is not None:
                values.append(v)

        current = raw_scores[idx].get(key)
        if current is None or not values:
            return MISSING_SCORE

        max_val = max(values)
        min_val = min(values)

        if max_val == min_val:
            # B0-A BUG #2 v1: distinguish "no signal extracted" (max==min==0)
            # from "genuine tied non-zero signal" (max==min==X, X>0). The
            # no-signal case must propagate MISSING_SCORE so silent dim
            # omission in build_dimensions_v2 fires; otherwise we'd ship a
            # fake 70/70 tie row.
            #
            # B0-A BUG #2 v2: extend v1 to also check per-product
            # `_<signal>_missing` flags. Partial-coverage extraction
            # scenarios (e.g. both products have 1 spec field populated,
            # _score_specs returns ~1.0 for both → max==min==1.0 > 0) fell
            # through to `return 70.0` in v1 — phantom (70,70) literal pair
            # surfaced by the 24-query bias re-run. Flag check catches it.
            signal_kind = key.replace("_raw", "")
            flag_key = f"_{signal_kind}_missing"
            both_sides_flagged_missing = all(
                rs.get(flag_key) for rs in raw_scores
            )
            if max_val == 0 or both_sides_flagged_missing:
                return MISSING_SCORE
            # S3 A1 — genuine non-missing tie returns the band midpoint (65
            # dampened / 70 legacy), NOT a manufactured extreme.
            return (
                _DIM_NORM_TIE_LEGACY if _dim_norm_dampening_disabled()
                else _DIM_NORM_TIE_DAMPENED
            )

        # Legacy hatch path: raw direction-only ratio + 30–100 spread (no
        # dampening, no magnitude-awareness — full legacy behavior).
        if _dim_norm_dampening_disabled():
            if higher_better:
                ratio = (current - min_val) / (max_val - min_val)
            else:
                ratio = (max_val - current) / (max_val - min_val)
            return round(_DIM_NORM_FLOOR_LEGACY + ratio * _DIM_NORM_SPAN_LEGACY, 1)

        # S3 L3 v2 — MAGNITUDE-AWARE ratio (lever 2) into the dampened 45–85 band
        # (lever 1). A tiny relative gap → ~0.5 (tie at the 65 midpoint); a real
        # gap opens scaled by the excess past the tolerance. Kills the "+0.02%
        # product gets a 40pt lead" noise while keeping genuine leads.
        ratio = _magnitude_aware_ratio(current, min_val, max_val, higher_better)
        return round(_DIM_NORM_FLOOR_DAMPENED + ratio * _DIM_NORM_SPAN_DAMPENED, 1)

    def _normalize_review(self, raw_scores: List[Dict], idx: int) -> float:
        """Normalize review score: rating/5 * 100."""
        rating = raw_scores[idx].get("review_raw")
        if rating is None:
            return MISSING_SCORE

        rating = max(1.0, min(5.0, rating))
        return round((rating - 1.0) / 4.0 * 80 + 20, 1)

    def _normalize_direct(self, raw_scores: List[Dict], idx: int, key: str) -> float:
        """Normalize a 0-1 raw score to 0-100."""
        val = raw_scores[idx].get(key)
        if val is None:
            return MISSING_SCORE
        return round(max(0, min(100, val * 100)), 1)

    def _compute_value_score(
        self,
        spec_score: float,
        price_score: float,
        price_tier: str,
        is_cross_tier: bool,
        priorities=None,
        *,
        spec_missing: bool | None = None,
        price_missing: bool | None = None,
    ) -> float:
        """Bundle C § 4a — delegate to module-level _compute_value_score so
        priority-driven coefficients (VALUE_FORMULA_BY_PRIORITY) replace the
        legacy hard-coded 0.6/0.4 split. Backwards-compat: priorities=None
        falls back to the default coefficients identical to the legacy
        formula, so all existing tests that don't pass priorities still
        produce the same number.

        S3 L3 v2 [gate re-review] forwards the authoritative `_spec_missing`/
        `_price_missing` flags (default None → legacy `== MISSING_SCORE`)."""
        return _compute_value_score(
            spec_score, price_score, priorities=priorities,
            price_tier=price_tier, is_cross_tier=is_cross_tier,
            spec_missing=spec_missing, price_missing=price_missing,
        )

    def _empty_result(self, count: int) -> Dict[str, Any]:
        """Return empty scoring result for edge cases."""
        dims = CATEGORY_DIMENSIONS["other"]
        other_weights = CATEGORY_DIMENSION_WEIGHTS["other"]
        scores = {}
        for i in range(count):
            scores[f"product_{i}"] = {
                "overall": MISSING_SCORE,
                "breakdown": {k: MISSING_SCORE for k in dims},
                "weights_used": dict(other_weights),
                "missing_data": list(dims),
            }
        return {
            "scores": scores,
            "winner_index": 0,
            "win_margin": 0,
            "scoring_method": "default",
        }

    def compute_dimension_winners(self, scoring_result: Dict[str, Any], product_names: List[str], category: str = "other") -> Dict[str, Any]:
        """Compute per-dimension winner between two products."""
        scores = scoring_result.get("scores", {})
        if len(scores) < 2 or len(product_names) < 2:
            return {}

        if category not in CATEGORY_DIMENSIONS:
            category = "other"

        # Infer category from breakdown keys if not provided explicitly
        b0 = scores.get("product_0", {}).get("breakdown", {})
        b1 = scores.get("product_1", {}).get("breakdown", {})

        dims = CATEGORY_DIMENSIONS[category]
        # Fallback: if breakdown keys don't match category dims, use whatever keys are there
        if b0 and not any(d in b0 for d in dims):
            dims = list(b0.keys())

        # S3 L3 v2 (d) — determine missingness from the EXPLICIT missing_data
        # lists, NOT by `== MISSING_SCORE` value-equality. A legitimately computed
        # 50.0 (rating 2.5★ → 50.0; reliability/popularity 0.5 → 50.0) must count
        # as a REAL score, not be dropped as "missing". A dim is missing for a
        # product only when it's absent from the breakdown OR listed in that
        # product's missing_data.
        md0 = set(scores.get("product_0", {}).get("missing_data") or [])
        md1 = set(scores.get("product_1", {}).get("missing_data") or [])

        winners = {}
        for dim in dims:
            missing0 = dim not in b0 or dim in md0
            missing1 = dim not in b1 or dim in md1
            s0 = b0.get(dim, MISSING_SCORE)
            s1 = b1.get(dim, MISSING_SCORE)

            if missing0 and missing1:
                winners[dim] = {"winner": "N/A", "margin": None}
            elif missing0:
                winners[dim] = {"winner": product_names[1], "margin": None}
            elif missing1:
                winners[dim] = {"winner": product_names[0], "margin": None}
            elif abs(s0 - s1) < 3.0:
                winners[dim] = {"winner": "tie", "margin": round(abs(s0 - s1), 1)}
            elif s0 > s1:
                winners[dim] = {"winner": product_names[0], "margin": round(s0 - s1, 1)}
            else:
                winners[dim] = {"winner": product_names[1], "margin": round(s1 - s0, 1)}

        return winners

    @staticmethod
    def value_dim_for(category: str) -> str:
        """The dimension key carrying the "value" signal for `category`.

        Resolved from `_DIMENSION_SIGNAL_MAP` (the single source of truth that
        `_scale_value_weight` already uses) rather than a literal table, so a
        renamed dim or a 10th category needs no edit at the badge call sites.
        Unknown categories fall back to `other`, matching `compute_scores`.
        """
        dim_map = ScoringService._DIMENSION_SIGNAL_MAP.get(
            category, ScoringService._DIMENSION_SIGNAL_MAP["other"]
        )
        for dim, signal in dim_map.items():
            if signal == "value":
                return dim
        return "value_score"

    def apply_value_badges(
        self, products: List[Dict[str, Any]], scoring_result: Dict[str, Any],
    ) -> None:
        """Set `product["value_badge"]` in place for each product.

        Single implementation shared by the sync and streaming comparison call
        sites so the two cannot drift.

        Flag ON (ENABLE_CATEGORY_VALUE_BADGE): the value score is read from the
        dim `value_dim_for(scoring_result["category"])` names, and the price
        tier from the index-keyed `price_tiers_by_index`. When the value dim is
        genuinely absent, NO badge is set — an absent badge is honest, a
        defaulted one is a claim.

        Flag OFF: byte-identical to the pre-#102 call sites (literal
        `value_score` key with a 50 default, name-keyed tier lookup).
        """
        scores = (scoring_result or {}).get("scores") or {}
        legacy_tiers = (scoring_result or {}).get("price_tiers") or {}
        enabled = _category_value_badge_enabled()
        if enabled:
            value_dim = self.value_dim_for((scoring_result or {}).get("category", "other"))
            tiers_by_index = (scoring_result or {}).get("price_tiers_by_index") or {}
        for i, product in enumerate(products):
            breakdown = (scores.get(f"product_{i}") or {}).get("breakdown") or {}
            if enabled:
                value_score = breakdown.get(value_dim)
                if value_score is None:
                    continue
                price_tier = tiers_by_index.get(f"product_{i}", "mid")
            else:
                value_score = breakdown.get("value_score", 50)
                price_tier = legacy_tiers.get(product.get("name", ""), "mid")
            product["value_badge"] = self.compute_value_badge(value_score, price_tier)

    def compute_value_badge(self, value_score: float, price_tier: str) -> str:
        """Deterministic value badge from value_score and price tier.

        Returns: 'great_value', 'fair_price', 'premium_price', or 'overpriced'
        """
        if value_score >= 75:
            if price_tier == "luxury":
                return "fair_price"
            return "great_value"
        elif value_score >= 50:
            return "fair_price"
        elif value_score >= 25:
            return "premium_price"
        else:
            return "overpriced"

    def compute_tradeoff_pairs(
        self,
        dimension_winners: Dict[str, Any],
        product_names: List[str],
        winner_index: int,
        scores: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """Build tradeoff pairs from dimension winners.

        Pairs each winner-winning dimension with the loser's strongest dimension.
        Filters margins <= 5, returns max 3 sorted by combined impact.

        Faithful-Results F4.2 — when the winner SWEEPS all dimensions (the loser
        wins none by >5pt) the runner-up card was empty. When the optional
        `scores` (the per-product breakdown, `scoring_result["scores"]`) is
        provided, fall back to the loser's RELATIVELY-STRONGEST dimension (their
        highest raw sub-score) so the "where the runner-up wins" card always has
        the loser's best case. Backward-compatible: with no `scores`, a sweep
        still returns [] (the prior behavior the 3-arg callers/tests expect).
        """
        winner_name = product_names[winner_index]
        loser_name = product_names[1 - winner_index]

        winner_dims = []
        loser_dims = []

        for dim, info in dimension_winners.items():
            if info["winner"] in ("tie", "N/A") or info.get("margin") is None:
                continue
            if info["margin"] <= 5:
                continue
            entry = {
                "dimension": dim,
                "product": info["winner"],
                "margin": info["margin"],
            }
            if info["winner"] == winner_name:
                winner_dims.append(entry)
            elif info["winner"] == loser_name:
                loser_dims.append(entry)

        # F4.2 — winner sweeps (loser wins no dim by >5pt) but we have winner dims
        # and the per-product scores: surface the loser's relatively-strongest dim
        # so the runner-up card renders the loser's best case (not nothing).
        if winner_dims and not loser_dims and scores:
            fallback = self._loser_strongest_dim(scores, winner_index, loser_name)
            if fallback:
                loser_dims = [fallback]

        if not winner_dims or not loser_dims:
            return []

        winner_dims.sort(key=lambda x: x["margin"], reverse=True)
        loser_dims.sort(key=lambda x: x["margin"], reverse=True)

        pairs = []
        for i in range(min(len(winner_dims), len(loser_dims), 3)):
            pairs.append({
                "winner_wins": winner_dims[i],
                "loser_wins": loser_dims[i % len(loser_dims)],
            })

        pairs.sort(
            key=lambda p: p["winner_wins"]["margin"] + p["loser_wins"]["margin"],
            reverse=True,
        )

        return pairs[:3]

    def _loser_strongest_dim(
        self, scores: Dict[str, Any], winner_index: int, loser_name: str
    ) -> Optional[Dict[str, Any]]:
        """F4.2 helper — the loser's relatively-strongest dimension as a
        tradeoff entry, or None.

        'Relatively strongest' = the dimension where the loser's own raw
        sub-score is HIGHEST (their best showing), so the runner-up card names a
        real strength even when they lost every head-to-head. `margin` is the
        loser's lead over the winner on that dim when positive, else 0 (the card
        still renders the loser's best dimension as their case)."""
        loser_key = f"product_{1 - winner_index}"
        winner_key = f"product_{winner_index}"
        loser_breakdown = ((scores.get(loser_key) or {}).get("breakdown") or {})
        winner_breakdown = ((scores.get(winner_key) or {}).get("breakdown") or {})
        if not loser_breakdown:
            return None
        # W4-6a guard (PO-RUBRIC-08; rulings R3/R14/R15), ON when either W4-6a
        # flag is: a dim is ELIGIBLE only if it is not in the loser's
        # missing_data (G), is numeric in the winner's breakdown (G), and the
        # loser leads it by >= 1.0 — which excludes every dim the winner leads
        # (G' is the > 5 subset) and every zero-margin claim, before the pick.
        guard = _value_dim_partial_signal_enabled() or _tie_is_not_missing_enabled()
        loser_md = (scores.get(loser_key) or {}).get("missing_data") or []
        best_dim = None
        best_val = None
        for dim, val in loser_breakdown.items():
            if not isinstance(val, (int, float)):
                continue
            if guard and (
                dim in loser_md
                or not isinstance(winner_breakdown.get(dim), (int, float))
                or round(val - winner_breakdown[dim], 1) < 1.0
            ):
                continue
            if best_val is None or val > best_val:
                best_val = val
                best_dim = dim
        if best_dim is None:
            return None
        w_val = winner_breakdown.get(best_dim)
        margin = round(best_val - w_val, 1) if isinstance(w_val, (int, float)) else 0
        return {
            "dimension": best_dim,
            "product": loser_name,
            "margin": max(margin, 0),
        }

    def compute_confidence(
        self,
        products: List[Dict[str, Any]],
        shopping_count: int = 0,
        cached: bool = False,
    ) -> Dict[str, Any]:
        """Bundle C § 5a — delegate to module-level compute_confidence.
        Legacy callers pass a single `shopping_count` kwarg; we feed it
        into the first product so the new per-product computation sees
        it. Result includes both the legacy {price, rating, specs}
        per-leg dicts AND the new {legs, overall} contract."""
        # Inject the legacy single shopping_count into the first product
        # so the new contract (per-product shopping_count) reads it.
        enriched = []
        for i, p in enumerate(products or []):
            if i == 0 and shopping_count and "shopping_count" not in p:
                enriched.append({**p, "shopping_count": shopping_count})
            else:
                enriched.append(p)
        return compute_confidence(enriched, cached=cached)

    @staticmethod
    def _apply_capped_adjustments(
        weights: Dict[str, float],
        deltas: Dict[str, float],
        original: Dict[str, float],
        max_ratio: float,
    ) -> Dict[str, float]:
        """Apply deltas to weights with per-dimension capping and renormalization."""
        for dim in weights:
            if dim in deltas:
                max_shift = original[dim] * max_ratio
                clamped = max(-max_shift, min(max_shift, deltas[dim]))
                weights[dim] += clamped

        for _ in range(3):
            total = sum(weights.values())
            if total > 0:
                weights = {k: v / total for k, v in weights.items()}
            exceeded = False
            for dim in weights:
                max_shift = original[dim] * max_ratio
                if abs(weights[dim] - original[dim]) > max_shift + 0.0001:
                    exceeded = True
                    if weights[dim] > original[dim]:
                        weights[dim] = original[dim] + max_shift
                    else:
                        weights[dim] = original[dim] - max_shift
            if not exceeded:
                break

        total = sum(weights.values())
        if total > 0:
            weights = {k: v / total for k, v in weights.items()}
        return weights

    def apply_behavioral_adjustments(
        self,
        weights: Dict[str, float],
        behavior_profile: Dict[str, Any],
        category: str = "other",
    ) -> Dict[str, float]:
        """Apply behavioral profile adjustments to weights (capped at +/-10%).

        Operates on whichever dimension keys are present in weights dict.

        M20 #103: stored profiles carry the LEGACY universal sensitivity keys
        (`spec_score` / `review_score` / `price_score`), which intersect the
        category dimension sets in exactly one place (`review_score` in `other`)
        — so the layer was dead for 8 of 9 categories. With
        ENABLE_BEHAVIORAL_DIM_TRANSLATION on, the sensitivity is re-keyed onto
        `category`'s own dims first. `category` defaults to "other" (as
        `apply_cohort_adjustments` already does) so existing callers are
        unchanged.
        """
        sensitivity = behavior_profile.get("dimension_sensitivity", {})
        if not sensitivity:
            return weights

        if _behavioral_dim_translation_enabled():
            sensitivity = _translate_sensitivity(sensitivity, category)
            if not sensitivity:
                return weights

        original = dict(weights)
        avg_sensitivity = sum(sensitivity.values()) / len(sensitivity) if sensitivity else 0
        deltas: Dict[str, float] = {}
        for dim in weights:
            if dim in sensitivity:
                deltas[dim] = (sensitivity[dim] - avg_sensitivity) * weights[dim]

        return self._apply_capped_adjustments(weights, deltas, original, MAX_BEHAVIORAL_SHIFT_RATIO)

    def apply_cohort_adjustments(
        self,
        weights: Dict[str, float],
        cohort_profile: Optional[Dict[str, Any]],
        category: str = "other",
    ) -> Dict[str, float]:
        """S3 L3 v2 (c) — nudge the dimension weights toward the COHORT's inferred
        priorities, capped at ±10% of each dim's category weight (like behavioral
        — an inferred signal is weaker than an explicit ±30% preference). Reuses
        the CATEGORY_PRIORITY_ADJUSTMENTS mapping, scaled so the cohort nudge
        fits inside the ±10% cap (the priority deltas are sized for ±30%).
        No-op when cohort_profile is empty or has no priorities."""
        if not cohort_profile:
            return weights
        priorities = cohort_profile.get("priorities") or []
        if not priorities:
            return weights

        cat_priority_adj = CATEGORY_PRIORITY_ADJUSTMENTS.get(category, {})
        # Priority deltas are tuned for the ±30% explicit cap; scale to ±10% so
        # the inferred cohort signal lands within the behavioral band.
        scale = MAX_BEHAVIORAL_SHIFT_RATIO / MAX_WEIGHT_SHIFT_RATIO  # 0.10/0.30
        original = dict(weights)
        deltas: Dict[str, float] = {}
        for priority in priorities:
            for dim, delta in cat_priority_adj.get(priority, {}).items():
                if dim in weights:
                    deltas[dim] = deltas.get(dim, 0.0) + delta * scale

        return self._apply_capped_adjustments(weights, deltas, original, MAX_BEHAVIORAL_SHIFT_RATIO)

    def apply_session_signals(
        self,
        weights: Dict[str, float],
        session_signals: Dict[str, Any],
    ) -> Dict[str, float]:
        """Apply in-session signal adjustments to weights (capped at +/-5%).

        Operates on whichever dimension keys are present in weights dict.
        Tab-to-dimension mapping finds the first matching key in the weights.
        """
        dwell = session_signals.get("tab_dwell_ms", {})
        if not dwell:
            return weights

        # Dynamic tab → dimension mapping: find the best match in current weights
        # "specs" tab → first spec-like dim, "reviews" → first review-like dim
        dim_keys = list(weights.keys())
        tab_dim_map = {}
        for tab in dwell:
            if tab == "specs" and len(dim_keys) > 0:
                tab_dim_map[tab] = dim_keys[0]  # First dim is typically spec-related
            elif tab == "reviews" and len(dim_keys) > 2:
                tab_dim_map[tab] = dim_keys[2]  # Third dim is typically review-related
            elif tab == "overview" and len(dim_keys) > 3:
                tab_dim_map[tab] = dim_keys[3]  # Fourth dim as price/value proxy

        total_dwell = sum(dwell.values())
        if total_dwell == 0:
            return weights

        original = dict(weights)
        avg_ratio = 1.0 / len(dwell) if dwell else 0
        deltas: Dict[str, float] = {}
        for tab, ms in dwell.items():
            dim = tab_dim_map.get(tab)
            if dim and dim in weights:
                ratio = ms / total_dwell
                deltas[dim] = (ratio - avg_ratio) * weights[dim]

        return self._apply_capped_adjustments(weights, deltas, original, MAX_SESSION_SHIFT_RATIO)

    @staticmethod
    def _extract_number(text: str) -> Optional[float]:
        """Extract the first number from a text string."""
        if not text:
            return None
        match = re.search(r'[\d,]+\.?\d*', text.replace(",", ""))
        if match:
            try:
                return float(match.group())
            except ValueError:
                return None
        return None

    def build_scores_summary(self, scoring_result: Dict[str, Any], product_names: List[str]) -> str:
        """Build a text summary of scores for the GPT verdict prompt."""
        if not scoring_result or "scores" not in scoring_result:
            return ""

        lines = ["Product scores (deterministic, qualitative summary):"]
        scores = scoring_result["scores"]

        # Detect category from breakdown keys
        sample_breakdown = scores.get("product_0", {}).get("breakdown", {})
        category = "other"
        for cat, dims in CATEGORY_DIMENSIONS.items():
            if set(dims) == set(sample_breakdown.keys()):
                category = cat
                break

        dims = CATEGORY_DIMENSIONS.get(category, CATEGORY_DIMENSIONS["other"])

        # Qualitative relatives only — NEVER emit raw scores/points to the GPT verdict.
        # The verdict must reason on facts, not internal numbers (score-leak backstop).
        # PCT-F1: the Price facts block at the end states shown prices, not scores; the rule above holds.
        top_overall = max(
            (scores[f"product_{i}"]["overall"] for i in range(len(product_names))
             if f"product_{i}" in scores),
            default=0,
        )
        for i, name in enumerate(product_names):
            key = f"product_{i}"
            if key not in scores:
                continue
            ps = scores[key]
            overall = ps["overall"]
            breakdown = ps["breakdown"]
            # CR-DELTA-CORRECTNESS-07(a), ruling R3 — read the index-keyed mirror
            # (M20 #102). `price_tiers` is keyed on the RAW brand+name while
            # `name` here is the deduped display spelling, so a brand-repeating
            # product read "unknown". Legacy name lookup kept as the fallback for
            # a hand-built result that carries no index map.
            tier = (scoring_result.get("price_tiers_by_index") or {}).get(
                key, scoring_result.get("price_tiers", {}).get(name, "unknown"))
            # Rank word: the highest-overall product is the stronger one; others are
            # "comparable" (close) or "slightly behind" (further back).
            if overall >= top_overall:
                rank_word = "stronger overall"
            elif top_overall - overall <= 5:
                rank_word = "comparable overall"
            else:
                rank_word = "slightly behind overall"
            lines.append(f"  {name}: {rank_word} (price tier: {tier})")
            dim_strs = []
            for dim in dims:
                display = DIMENSION_DISPLAY_NAMES.get(dim, dim.replace("_score", ""))
                mine = breakdown.get(dim, 50)
                # Compare against the best of the OTHER products on this dimension.
                others = [
                    scores[f"product_{j}"]["breakdown"].get(dim, 50)
                    for j in range(len(product_names))
                    if j != i and f"product_{j}" in scores
                ]
                best_other = max(others) if others else mine
                if mine > best_other:
                    word = "stronger"
                elif mine < best_other:
                    word = "weaker"
                else:
                    word = "comparable"
                dim_strs.append(f"{display}: {word}")
            lines.append(f"    Per dimension: {', '.join(dim_strs)}")

        winner_idx = scoring_result.get("winner_index", 0)
        margin = scoring_result.get("win_margin", 0)
        if len(product_names) >= 2:
            lead_word = "clear lead" if margin >= 8 else "narrow lead"
            lines.append(f"  Score winner: {product_names[winner_idx]} ({lead_word})")

        dim_winners = scoring_result.get("dimension_winners", {})
        if dim_winners:
            dim_parts = []
            for dim in dims:
                w = dim_winners.get(dim, {})
                winner = w.get("winner", "N/A")
                display = DIMENSION_DISPLAY_NAMES.get(dim, dim.replace("_score", ""))
                dim_parts.append(f"{display}={winner}")
            lines.append(f"  Dimension leaders: {', '.join(dim_parts)}")

        if scoring_result.get("is_cross_tier"):
            lines.append("  Note: Products are in different price tiers — value scoring adjusted for tier expectations.")

        # PCT-F1: the Price facts block, rendered from the price_facts stamp of compute_scores alone (never
        # the switch); no key: no block and the summary byte-identical; a fault ships the summary without it.
        facts = scoring_result.get("price_facts")
        if facts is not None:
            try:
                lines.extend(_pf_block_lines(facts, product_names))
            except Exception as exc:  # noqa: BLE001 -- the summary ships without the block
                logger.warning("PRICE_FACTS block skipped type=%s", type(exc).__name__)

        return "\n".join(lines)


# Module-level singleton
_scoring_service = None


def get_scoring_service() -> ScoringService:
    """Get or create the scoring service singleton."""
    global _scoring_service
    if _scoring_service is None:
        _scoring_service = ScoringService()
    return _scoring_service


# Bundle E § Decision 4 — perceived-score calibration.
# Formula: clamp(70 + (raw_score - 50) * 0.5, 60, 95).
# Honesty guard: when every raw_signal < 40, force display < 70 (still ≥60).
_CALIBRATION_CEILING = 95
_CALIBRATION_FLOOR = 60
_HONESTY_GUARD_THRESHOLD = 40
_HONESTY_GUARD_CEILING = 69


def calibrate_score(
    raw_score: float | None,
    raw_signals: list[float] | None = None,
    *,
    has_signal: bool = True,
) -> int | None:
    """Calibrate a raw 0–100 score into the [60, 95] honest display band.

    Bundle C § 2c (A.4.3): when `has_signal=False`, short-circuit to None
    so downstream A.4.9 silent-dim-omission can route missing-data dims
    through cleanly — no phantom 60-floor sneaks into the response.

    `raw_signals` (optional list of contributing raw values): when ALL
    fall below the honesty-guard threshold (40), the display is capped
    at 69 so weak-evidence comparisons never inflate above the
    'genuinely respectable' band.

    Backwards-compat: `has_signal=True` (the default) preserves the
    legacy int-returning behavior for every existing call site.
    """
    if not has_signal:
        return None
    if raw_score is None:
        # Defensive — has_signal=True but raw_score=None means a caller
        # forgot to pass has_signal=False. Default to the calibration
        # floor rather than crashing.
        return _CALIBRATION_FLOOR
    base = 70 + (raw_score - 50) * 0.5
    base = max(_CALIBRATION_FLOOR, min(_CALIBRATION_CEILING, base))
    display = int(round(base))
    if raw_signals and all(s < _HONESTY_GUARD_THRESHOLD for s in raw_signals):
        display = max(_CALIBRATION_FLOOR, min(_HONESTY_GUARD_CEILING, display))
    return display


# Bundle E § Decision 2 — self-describing dimensions[] contract.
# Always emits 3 core dims (price, reviews, value); 0..3 contextual.
# Never emits a dim where either product lacks the underlying data.
# (B0-B Item 3: dropped `_POPULARITY_MIN_REVIEW_COUNT = 50` — only the
# deleted `_dim_popularity` builder consumed it.)
_NEUTRAL_DISPLAY_SCORE = 75


def _get_price(product: dict) -> float | None:
    price = product.get("price")
    if isinstance(price, dict):
        return price.get("amount")
    return None


def _get_currency(product: dict) -> str:
    price = product.get("price")
    if isinstance(price, dict):
        return price.get("currency", "BHD")
    return "BHD"


# F2.4 tie threshold — kept identical to compute_dimension_winners (line ~1463)
# so the v2 per-dim winner and the legacy dimension_winners agree on what
# counts as a tie. Sub-threshold margins resolve to None (NOT a phantom
# winner — B0-A phantom-tie invariant).
_DIM_WINNER_TIE_MARGIN = 3.0


def _dim_winner(
    score_a,
    score_b,
    confidence: str | None = None,
    *,
    was_missing_a: bool = False,
    was_missing_b: bool = False,
) -> int | None:
    """Authoritative per-dimension winner index for the v2 dimensions tab.

    Returns 0 (product A wins this dim), 1 (product B wins), or None
    (tie / limited data). The frontend `Dimension.winner?: 0 | 1 | null`
    contract reads this directly instead of re-deriving from the bars.

    None when: either score is missing/MISSING_SCORE, confidence is "low"
    (limited-data rows must not declare a winner), EXACTLY ONE side's data
    was missing (S2 I3.5 — Decision B: crowning the real-score side over a
    MISSING side is false certainty — we don't know the other product on
    this dim), or the absolute margin is under the tie threshold.

    `was_missing_a`/`was_missing_b` are explicit per-side gap flags plumbed
    from the dim builders (more robust than sniffing the MISSING_SCORE=50
    sentinel, which can coincide with a legitimately calibrated 50).
    """
    if score_a is None or score_b is None:
        return None
    # S2 I3.5 — any side's data missing → no winner. Catches BOTH the asymmetric
    # one-sided case Decision B targets AND the both-missing case (both flags
    # set), now that `was_missing_a/b` are authoritatively plumbed. (S3 L3 v2
    # gate re-review: dropped the redundant `score_a==MISSING_SCORE and
    # score_b==MISSING_SCORE` value-equality check that used to live here — it
    # only fired on a genuine real-50/50 tie, which the tie-margin check below
    # already returns None for, and the sentinel-sniff was the very collision
    # this pass eliminates.)
    if was_missing_a or was_missing_b:
        return None
    if confidence == "low":
        return None
    try:
        a = float(score_a)
        b = float(score_b)
    except (TypeError, ValueError):
        return None
    if abs(a - b) < _DIM_WINNER_TIE_MARGIN:
        return None
    return 0 if a > b else 1


# INC-PCT1: price_basis (compute_scores' stamp) gives the per-ml view of the row; None or raw: today's row.
def _dim_price(products: list[dict], price_basis: dict | None = None) -> dict:
    a, b = products[0], products[1]
    pa, pb = _get_price(a) or 0.0, _get_price(b) or 0.0
    caption_key = None  # Bundle C § 2b A.4.4 — limited_data marker for missing-data path
    if pa <= 0 or pb <= 0:
        score_a = score_b = _NEUTRAL_DISPLAY_SCORE
        delta = "Price data unavailable"
        confidence = "low"
        caption_key = "limited_data"
    else:
        lo, hi = min(pa, pb), max(pa, pb)
        ratio = lo / hi
        winner_raw = 80
        loser_raw = 50 + 30 * ratio
        if pa <= pb:
            score_a, score_b = calibrate_score(winner_raw), calibrate_score(loser_raw)
        else:
            score_a, score_b = calibrate_score(loser_raw), calibrate_score(winner_raw)
        diff = round(abs(pa - pb), 2)
        currency = _get_currency(a) if pa <= pb else _get_currency(b)
        delta = f"{currency} {diff:g} less"
        sizes = _pct1_per_ml_sizes(products, price_basis)  # INC-PCT1: the per-ml view, else None (raw)
        if sizes is not None:
            # INC-PCT1: per ml (the cheaper side, the scores and the caption per 100 ml)
            score_a, score_b, delta = _pct1_price_row(a, b, pa, pb, sizes)
        confidence = "high"
    result = {
        "key": "price", "label": "Price",
        "score_a": score_a, "score_b": score_b,
        "delta_text": delta, "confidence": confidence, "is_core": True,
    }
    if caption_key:
        result["caption_key"] = caption_key
    return result


def _dim_reviews(products: list[dict]) -> dict:
    a, b = products[0], products[1]
    ra, rb = a.get("rating"), b.get("rating")
    # Non-numeric rating shapes (e.g. {} from upstream extraction) are missing data
    ra = ra if isinstance(ra, (int, float)) else None
    rb = rb if isinstance(rb, (int, float)) else None
    # Task C6: a synthetic rating injected by derive_rating_from_scores
    # (response_builder mutates pd_item["rating"] + flags rating_derived=True
    # BEFORE dimensions are built) is NOT a real review score — the frontend
    # renders N/A for it. Treat a derived rating as MISSING so this dim takes
    # the "Limited review data" path instead of asserting "x stars higher"
    # against a displayed N/A. The flag rides on the same product dict passed
    # here, so no threading is needed. `is True` keeps an explicit False real.
    if a.get("rating_derived") is True:
        ra = None
    if b.get("rating_derived") is True:
        rb = None
    caption_key = None  # Bundle C § 2b A.4.4
    if ra is None or rb is None:
        score_a = score_b = _NEUTRAL_DISPLAY_SCORE
        delta = "Limited review data"
        confidence = "low"
        caption_key = "limited_data"
    else:
        score_a = calibrate_score(40 + ra * 10)
        score_b = calibrate_score(40 + rb * 10)
        diff = round(abs(ra - rb), 1)
        if diff == 0:
            delta = "Same rating"
        else:
            delta = f"{diff} stars higher"
        confidence = "high"
    result = {
        "key": "reviews", "label": "Reviews",
        "score_a": score_a, "score_b": score_b,
        "delta_text": delta, "confidence": confidence, "is_core": True,
    }
    if caption_key:
        result["caption_key"] = caption_key
    return result


# INC-PCT1: price_basis (compute_scores' stamp) gives the per-ml view of the row; None or raw: today's row.
def _dim_value(products: list[dict], is_cross_tier: bool = False, price_basis: dict | None = None) -> dict:
    """Bundle C § 2g — kill the `rating or 4.0` fabricated default. When
    either rating OR price is missing on either side, the value ratio
    cannot be computed honestly; short-circuit to a neutral display
    score + low-confidence flag (mirrors the _dim_price / _dim_reviews
    pattern at lines 1411 / 1438). No phantom 4.0 stars, no phantom
    0.1 ratio injection.

    Bundle D A.6.3: when `is_cross_tier=True` (price tiers disagree e.g.
    budget vs luxury), the delta_text gets a cross-tier prefix so the
    user understands the value math is happening across different
    market positions, not within the same tier.
    """
    a, b = products[0], products[1]
    pa_raw = _get_price(a)
    pb_raw = _get_price(b)
    ra = a.get("rating")
    rb = b.get("rating")
    # Non-numeric rating shapes (e.g. {} from upstream extraction) are missing data
    ra = ra if isinstance(ra, (int, float)) else None
    rb = rb if isinstance(rb, (int, float)) else None
    # A5 — a derived/estimated rating (rating_derived=True, set by
    # derive_rating_from_scores OR gpt_review_aggregate) must not feed the value
    # ratio; treat it as missing so the value dim takes the "Limited value data"
    # path instead of computing a value-per-star off a synthetic star count. Same
    # guard _dim_reviews uses. `is True` keeps an explicit False real.
    if a.get("rating_derived") is True:
        ra = None
    if b.get("rating_derived") is True:
        rb = None

    # Honest-fallback: if any side lacks price or rating, the value ratio
    # is undefined. Return neutral display score with low confidence so
    # downstream calibration + UI don't surface a fake winner.
    if pa_raw is None or pb_raw is None or ra is None or rb is None or pa_raw <= 0 or pb_raw <= 0:
        return {
            "key": "value", "label": "Value",
            "score_a": _NEUTRAL_DISPLAY_SCORE, "score_b": _NEUTRAL_DISPLAY_SCORE,
            "delta_text": "Limited value data",
            "confidence": "low", "is_core": True,
            # Bundle C § 2b A.4.4 — limited_data marker for the missing-data path
            "caption_key": "limited_data",
        }

    pa, pb = float(pa_raw), float(pb_raw)
    ra_f, rb_f = float(ra), float(rb)
    va = ra_f / pa
    vb = rb_f / pb
    sizes = _pct1_per_ml_sizes(products, price_basis)  # INC-PCT1: the per-ml view, else None (raw)
    if sizes is not None:
        # INC-PCT1: rating per per-ml price (va = ra * sa / pa) in Decimal, so equal per-ml values
        # give equal floats; the buckets below are unchanged
        from decimal import Decimal

        va = float(Decimal(str(ra_f)) * sizes[0] / Decimal(str(pa)))
        vb = float(Decimal(str(rb_f)) * sizes[1] / Decimal(str(pb)))
    hi = max(va, vb)
    if hi <= 0:
        # Defensive — both ratings zero or negative; should not happen for
        # real review data but keeps the function total.
        return {
            "key": "value", "label": "Value",
            "score_a": _NEUTRAL_DISPLAY_SCORE, "score_b": _NEUTRAL_DISPLAY_SCORE,
            "delta_text": "Limited value data",
            "confidence": "low", "is_core": True,
            # Bundle C § 2b A.4.4 — limited_data marker for the missing-data path
            "caption_key": "limited_data",
        }
    score_a = calibrate_score(50 + 35 * (va / hi))
    score_b = calibrate_score(50 + 35 * (vb / hi))
    # Bundle D Task 2.B.5 (A.6.2) — richer delta_text. Vary copy by
    # magnitude of value-ratio gap so the user sees more than 2 hardcoded
    # strings. Magnitude buckets (relative): tiny (<5%), small (5-15%),
    # moderate (15-35%), large (>35%).
    if va == vb:
        delta = "Comparable value"
    else:
        winner_va = va > vb
        gap_ratio = abs(va - vb) / hi  # 0..1
        if gap_ratio < 0.05:
            delta = "Nearly identical value"
        elif gap_ratio < 0.15:
            # L1.4 — banned-word audit: "better" is on the test_dimensions_builder
            # banned list. Rephrase using the same factual register as the
            # other gap-ratio buckets ("Noticeably more...", "Substantially
            # stronger...").
            delta = (
                "Slightly higher value here"
                if winner_va else "Slightly higher value on the other side"
            )
        elif gap_ratio < 0.35:
            delta = (
                "Noticeably more per dinar here"
                if winner_va else "Noticeably more per dinar on the other side"
            )
        else:
            delta = (
                "Substantially stronger value ratio"
                if winner_va else "Substantially stronger value on the other side"
            )
    if sizes is not None:
        delta = _PCT1_VALUE_WORDS.get(delta, delta)  # INC-PCT1: the per-ml words
    # Bundle D A.6.3 — cross-tier framing prefix. When the two products
    # sit in different price tiers (budget vs mid vs premium vs luxury vs
    # top_tier), the value-ratio comparison is happening across market
    # positions, not within one tier. Prefix the delta so the user
    # understands the framing.
    if is_cross_tier and delta not in ("Comparable value", "Comparable value per ml"):  # INC-PCT1
        delta = f"Across tiers — {delta.lower()[0]}{delta[1:]}" if delta else delta
    return {
        "key": "value", "label": "Value",
        "score_a": score_a, "score_b": score_b,
        "delta_text": delta, "confidence": "medium", "is_core": True,
        # Bundle D A.6.3 — expose cross-tier flag on the dim so FE can
        # render a different visual treatment if desired (caption, icon,
        # etc.). is_cross_tier on the parent scoring_result is also still
        # available; this is just a per-dim convenience flag.
        "is_cross_tier": bool(is_cross_tier),
    }


# B0-B Item 3 (audit MED #1) — the hand-coded `_dim_dpi`, `_dim_popularity`,
# and `_dim_build_quality` builders previously sat here. They were never
# called from `build_dimensions_v2` (Lane 1 L1.3 rewrite, line ~2255 below
# routes ALL same-category comparisons through the CATEGORY_DIMENSIONS
# lookup). `_dim_dpi` was also a latent AttributeError risk — it called
# `a.get("specs", {}).get("dpi")` which crashes when specs=None post the
# L2 timeout contract. Existing regression tests (test_dimensions_builder
# and test_scoring_dimensions_v2) already pin that the `dpi`, `popularity`,
# and `build_quality` keys must NOT appear in `build_dimensions_v2` output,
# so deleting the dead definitions is safe.


# Bundle D Task 2.B.3 (A.8.1) — human-readable labels for the
# category-specific dim keys in CATEGORY_DIMENSIONS. Each category's
# per-dim scores are projected from `scoring_result["scores"]` via the
# generic `_dim_from_category_lookup` adapter using these labels.
_DIMENSION_LABELS = {
    # electronics (also exposed for other paths that may render them)
    "performance_score": "Performance",
    "value_score": "Value",
    "build_quality_score": "Build quality",
    "feature_score": "Features",
    "ecosystem_score": "Ecosystem",
    "futureproof_score": "Future-proofing",
    # grocery
    "nutrition_score": "Nutrition",
    "ingredient_score": "Ingredients",
    "taste_score": "Taste",
    "serving_value_score": "Serving value",
    "dietary_score": "Dietary fit",
    "availability_score": "Availability",
    # supplements
    "efficacy_score": "Efficacy",
    "safety_score": "Safety",
    "dosage_score": "Dosage",
    "form_score": "Form",
    "trust_score": "Trust",
    # makeup
    "shade_score": "Shade range",
    "longevity_score": "Longevity",
    "skin_compat_score": "Skin compatibility",
    "finish_score": "Finish",
    "ingredient_safety_score": "Ingredient safety",
    "perf_value_score": "Performance vs value",
    # skincare
    "actives_score": "Active ingredients",
    "evidence_score": "Evidence",
    "formulation_score": "Formulation",
    "sensory_score": "Sensory",
    "results_value_score": "Results vs value",
    # haircare
    "hair_match_score": "Hair match",
    "results_score": "Results",
    "scent_score": "Scent",
    "multi_value_score": "Multi-use value",
    "scalp_score": "Scalp",
    # fragrances
    "character_score": "Character",
    "projection_score": "Projection",
    "versatility_score": "Versatility",
    "wear_value_score": "Wear value",
    "presentation_score": "Presentation",
    # fashion
    "craft_score": "Craftsmanship",
    "fit_score": "Fit",
    "style_score": "Style",
    "durability_score": "Durability",
    "heritage_score": "Heritage",
    "cpw_score": "Cost per wear",
    # other
    "function_score": "Function",
    "build_score": "Build",
    "review_score": "Reviews",
    "reliability_score": "Reliability",
    "feature_match_score": "Feature match",
}


def _dim_from_category_lookup(
    dim_key: str,
    scoring_result: dict,
    products_data: list[dict] | None = None,
) -> dict | None:
    """Lane 1 L1.3 — generic dim builder driven by CATEGORY_DIMENSIONS.

    Projects the per-dim score from `scoring_result["scores"]["product_i"]
    ["breakdown"][dim_key]`. (Bug fix: previously read
    `scores.product_i[dim_key]` which never resolves; the live shape nests
    breakdowns under a `breakdown` sub-dict — verified against the
    iphone15_vs_galaxys24, tomford_vs_creed, and now_vs_solgar prod
    captures used by the Lane 1 fixtures.)

    Emits with the `_score` suffix stripped from the dim key so the
    frontend renders `performance` / `longevity` / `efficacy` rather than
    `performance_score` / `longevity_score` / `efficacy_score`.

    Returns None when both products have MISSING_SCORE — same silent-
    omission contract as the hand-coded `_dim_X` builders.
    """
    scores_map = scoring_result.get("scores", {}) or {}
    a_score_dict = scores_map.get("product_0", {}) or {}
    b_score_dict = scores_map.get("product_1", {}) or {}

    # Bundle E Lane 1 — the live structure is
    # `scores.product_i.breakdown.<dim>_score`; fall back to the flat layout
    # for legacy fixtures that pre-date the breakdown wrap.
    a_breakdown = a_score_dict.get("breakdown") or {}
    b_breakdown = b_score_dict.get("breakdown") or {}
    score_a = a_breakdown.get(dim_key)
    if score_a is None:
        score_a = a_score_dict.get(dim_key)
    score_b = b_breakdown.get(dim_key)
    if score_b is None:
        score_b = b_score_dict.get(dim_key)

    # S3 L3 v2 [gate finding B — SECOND site] — determine missingness from the
    # EXPLICIT per-product `missing_data` list (the producer's source of truth)
    # + a genuinely-absent breakdown value (score is None), NEVER `==
    # MISSING_SCORE` value-equality. A legitimately computed 50.0 (rating 2.5★ →
    # _normalize_review=50.0; reliability/popularity 0.5 → _normalize_direct=
    # 50.0) is a REAL score — value-equality flagged it 'was missing' so
    # build_dimensions_v2's one-sided-missing suppression (Decision B) hid its
    # winner while the rating was on screen. `dim_key` here is the full
    # CATEGORY_DIMENSIONS key (with `_score` suffix), exactly the form stored in
    # missing_data (see compute_scores: `missing_dims = [dim for dim in dims ...]`).
    #
    # Legacy/synthetic shape (no `missing_data` key at all) predates the list and
    # still uses the sentinel VALUE as the gap marker — distinguish "key present
    # & None" (real: no gaps) from "key absent" (legacy) via the _ABSENT sentinel
    # so the real no-gap path never falls back to value-equality. Mirror the
    # reconciliation in count_missing_dim_cells.
    _ABSENT = object()

    def _was_missing(score, score_dict) -> bool:
        if score is None:
            return True  # genuinely absent from the breakdown
        md = score_dict.get("missing_data", _ABSENT)
        if md is not _ABSENT:
            return dim_key in (md or ())  # authoritative real shape
        return score == MISSING_SCORE  # legacy/synthetic fallback

    was_missing_a = _was_missing(score_a, a_score_dict)
    was_missing_b = _was_missing(score_b, b_score_dict)

    # Both missing → silent omission per § 2h
    if was_missing_a and was_missing_b:
        return None

    label = _DIMENSION_LABELS.get(dim_key, dim_key.replace("_score", "").replace("_", " ").title())
    # L1.3: emit user-friendly key without the `_score` suffix
    public_key = dim_key[:-6] if dim_key.endswith("_score") else dim_key
    return {
        "key": public_key,
        "label": label,
        "score_a": score_a,
        "score_b": score_b,
        # L1.4 composes richer delta_text per category; until then keep
        # the value minimal (per-row spec winner + bar chart already
        # carry the visual signal).
        "delta_text": _compose_delta_text(public_key, products_data or [], score_a, score_b),
        "confidence": "medium",
        "is_core": False,
        "was_missing_a": was_missing_a,
        "was_missing_b": was_missing_b,
    }


def _compose_delta_text(
    dim_key: str,
    products: list[dict],
    score_a,
    score_b,
) -> str:
    """L1.4 — best-effort category-aware delta phrase. Falls back to a
    score-margin summary when no concrete spec hook fires.

    Honours the FIVE critical rules (no scary copy, no backend internals,
    no `estimated` leakage). Strings are short + presentational so the
    bar-chart caption stays readable on narrow phones.
    """
    # S3 L3 v2 [gate finding B] — bail only on a genuinely-absent value (None),
    # NOT on a real computed 50.0 (== MISSING_SCORE value-equality would blank
    # the caption for an honest middling score).
    if score_a is None or score_b is None:
        return ""
    try:
        margin = abs(float(score_a) - float(score_b))
    except (TypeError, ValueError):
        return ""
    if margin < 1.0:
        return "Comparable"
    if len(products) < 2:
        return f"+{margin:.0f}pt edge"

    p0_specs = (products[0] or {}).get("specs") or {}
    p1_specs = (products[1] or {}).get("specs") or {}

    def _winner_side() -> int:
        return 0 if float(score_a) > float(score_b) else 1

    # --- Electronics ----------------------------------------------------
    if dim_key == "performance":
        # Battery life is the most common driver. Fall back to RAM/storage.
        ba = p0_specs.get("battery_hours_estimated") or p0_specs.get("battery_life_hours")
        bb = p1_specs.get("battery_hours_estimated") or p1_specs.get("battery_life_hours")
        if ba and bb:
            try:
                bf_a, bf_b = float(ba), float(bb)
                if bf_a and bf_b:
                    pct = round(abs(bf_a - bf_b) / max(bf_a, bf_b) * 100)
                    return f"+{pct}% battery life" if pct >= 5 else f"+{margin:.0f}pt"
            except (TypeError, ValueError):
                pass
        return f"+{margin:.0f}pt performance"
    if dim_key == "build_quality":
        wa, wb = p0_specs.get("warranty_years"), p1_specs.get("warranty_years")
        if wa and wb:
            try:
                if float(wa) != float(wb):
                    side = "longer" if (float(wa) > float(wb)) == (_winner_side() == 0) else "longer"
                    return f"{max(float(wa), float(wb)):.0f}-year warranty {side}"
            except (TypeError, ValueError):
                pass
    if dim_key == "feature":
        return f"+{margin:.0f}pt features"
    if dim_key == "ecosystem":
        return f"+{margin:.0f}pt ecosystem"
    if dim_key == "futureproof":
        return f"+{margin:.0f}pt longevity outlook"

    # --- Fragrances -----------------------------------------------------
    # WS-B (Task B1): captions are qualitative — the bar magnitude carries
    # the score signal. NEVER emit "+{margin}pt" for a fragrance dim (the
    # raw score point-unit leaked on every fragrance bar). Legitimate
    # spec-fact branches (real hours / real sillage descriptors) stay.
    if dim_key == "longevity":
        la = p0_specs.get("longevity") or p0_specs.get("longevity_hours")
        lb = p1_specs.get("longevity") or p1_specs.get("longevity_hours")
        if la and lb:
            ha = _extract_hours(la)
            hb = _extract_hours(lb)
            if ha and hb:
                return f"{int(max(ha, hb))}h vs {int(min(ha, hb))}h"
        return "Longer-lasting"
    if dim_key == "projection":
        # SA-4: the real fragrance schema field is `sillage` (there is no
        # `projection` spec key) — reading the wrong key always fell through
        # to "+Npt projection". Read sillage; phrase qualitatively.
        sa = p0_specs.get("sillage") or p0_specs.get("projection")
        sb = p1_specs.get("sillage") or p1_specs.get("projection")
        if sa and sb:
            return f"{sa} vs {sb} projection"
        return "Stronger projection"
    if dim_key == "character":
        return "More distinctive"
    if dim_key == "versatility":
        return "More versatile"
    if dim_key == "presentation":
        return "Better presented"
    if dim_key == "wear_value":
        return "Better everyday value"

    # --- Supplements ----------------------------------------------------
    if dim_key == "dosage":
        ai_a = (p0_specs.get("active_ingredient") or "").strip()
        ai_b = (p1_specs.get("active_ingredient") or "").strip()
        if ai_a and ai_b:
            dose_a = _extract_dose(ai_a)
            dose_b = _extract_dose(ai_b)
            if dose_a and dose_b and dose_a != dose_b:
                hi = max(dose_a, dose_b)
                lo = min(dose_a, dose_b)
                # L4 cross-QA nit (2026-06-08): the previous `×` framing
                # ("5000× dose vs 1000×") read as a multiplier of the raw
                # IU dose, which is wrong. Render the unit when we can
                # detect it (IU / mg / mcg / g); else fall back to a
                # multiplier-only phrasing ("5× higher dose") that's
                # unambiguous.
                unit = _extract_dose_unit(ai_a) or _extract_dose_unit(ai_b)
                if unit:
                    return f"{hi:g} {unit} vs {lo:g} {unit}"
                multiplier = hi / lo if lo > 0 else 0
                if multiplier >= 1.5:
                    return f"{multiplier:.1f}× higher dose"
                return f"{hi:g} vs {lo:g} per serving"
        return f"+{margin:.0f}pt dosage"
    if dim_key == "efficacy":
        return f"+{margin:.0f}pt efficacy signal"
    if dim_key == "safety":
        return f"+{margin:.0f}pt safety profile"
    if dim_key == "serving_value":
        return f"+{margin:.0f}pt per-serving value"
    if dim_key == "form":
        fa, fb = p0_specs.get("form"), p1_specs.get("form")
        if fa and fb and fa != fb:
            return f"{fa} vs {fb}"
        return f"+{margin:.0f}pt form factor"
    if dim_key == "trust":
        return f"+{margin:.0f}pt brand trust"

    # --- Skincare / makeup / haircare / fashion / grocery / other ------
    # Wave-2 idle-time fix (2026-06-08): the previous bare "+28pt" fallback
    # rendered identically across 28 dim×category cells, making the design
    # cards look like stubbed copy. Append the dim label so the user sees
    # "+28pt nutrition", "+28pt craft", "+28pt actives", etc.
    generic_label = _DIM_LABEL_FALLBACKS.get(dim_key)
    if generic_label:
        return f"+{margin:.0f}pt {generic_label}"
    return f"+{margin:.0f}pt"


# Wave-2 fallback labels for the dim keys whose `_compose_delta_text`
# branches above don't have category-specific copy. Covers the 28 cells
# across grocery (5) / makeup (5) / skincare (6) / haircare (6) /
# fashion (6) / other (6). Ordering aligns with CATEGORY_DIMENSIONS.
_DIM_LABEL_FALLBACKS = {
    # --- electronics (build_quality fall-through when no warranty data) --
    "build_quality": "build quality",
    # --- grocery --------------------------------------------------------
    "nutrition": "nutrition",
    "ingredient": "ingredients",
    "taste": "taste",
    "dietary": "dietary fit",
    "availability": "availability",
    # --- makeup ---------------------------------------------------------
    "shade": "shade range",
    "skin_compat": "skin compatibility",
    "finish": "finish",
    "ingredient_safety": "ingredient safety",
    "perf_value": "performance value",
    # --- skincare -------------------------------------------------------
    "actives": "active ingredients",
    "evidence": "evidence",
    # skin_compat already covered above (shared with makeup)
    "formulation": "formulation",
    "sensory": "sensory",
    "results_value": "results value",
    # --- haircare -------------------------------------------------------
    "hair_match": "hair match",
    "results": "results",
    # ingredient already covered above (shared with grocery)
    "scent": "scent",
    "multi_value": "multi-use value",
    "scalp": "scalp",
    # --- fashion --------------------------------------------------------
    "craft": "craftsmanship",
    "fit": "fit",
    "style": "style",
    "durability": "durability",
    "heritage": "heritage",
    "cpw": "cost per wear",
    # --- other ----------------------------------------------------------
    "function": "function",
    "build": "build",
    "review": "reviews",
    # `value` is reserved by the core _dim_value builder — skip
    "reliability": "reliability",
    "feature_match": "feature match",
}


# F4.1 — qualitative longevity phrases map to representative hour values so a
# fragrance described "all day" is NOT scored/ranked BELOW one described
# "5-6 hours" (the prod contradiction: a no-digit "all day" parsed to None and
# lost to a numeric "5-6 hours"). Ranges chosen to be defensible mid-points.
_LONGEVITY_PHRASE_HOURS = (
    ("all day", 10.0), ("all-day", 10.0), ("eternal", 12.0), ("very long", 10.0),
    ("long lasting", 9.0), ("long-lasting", 9.0), ("excellent", 9.0),
    ("beast mode", 12.0), ("very strong", 10.0), ("strong", 8.0),
    ("moderate", 5.0), ("average", 5.0), ("decent", 5.0),
    ("short", 3.0), ("weak", 2.0), ("poor", 2.0), ("a few hours", 3.0),
    ("fleeting", 2.0),
)


def _extract_hours(value) -> float | None:
    """Pull an hours value out of a longevity string.

    Numeric forms first (`'8 hours'`, `'6-8h'`, a raw number). When there is NO
    digit, fall back to a QUALITATIVE phrase map (F4.1) so "all day" → ~10h
    instead of None (which would wrongly rank it below a numeric "5-6 hours").
    Returns None only when neither a number nor a known phrase is present."""
    if isinstance(value, (int, float)):
        return float(value)
    if not isinstance(value, str):
        return None
    match = re.search(r"(\d+(?:\.\d+)?)", value)
    if match:
        return float(match.group(1))
    low = value.lower()
    for phrase, hours in _LONGEVITY_PHRASE_HOURS:
        if phrase in low:
            return hours
    return None


# --------------------------------------------------------------------------- INC-RT1
# B-b server half (ENABLE_DIM_WINNER_TRUTH, default OFF; read per call by
# build_dimensions_v2 unless the caller hands its one read in). ON, on the DISPLAYED dims
# only (the overall scores, the crown and dimension_winners keep the composite):
#   (i)   a longevity or projection dim with two real scores and equal shown facts ships
#         the mean of the two scores on both sides, so _dim_winner returns None;
#   (i-c) longevity, two real scores, facts not equal: when one side is longer (the
#         truncated ranges order strictly, or the truncated first hours differ by a float
#         gap under 1 h) and the scores order the other way, the two scores swap;
#   (i-b) a longevity caption "Nh vs Nh" whose truncated ranges differ shows both ranges;
#   FIX1  (i), (i-c) and (i-b) read a longevity fact only in a canonical spelling: a fact
#         holding a second number ("8h-10h", "between 8 and 10 hours") leaves the dim as today;
#   (iii) a non-core dim with exactly one side's signal missing ships caption_key
#         limited_data (the winner loop of build_dimensions_v2).
# The facts are read exactly as _compose_delta_text reads them; a non-text fact is never
# equal. ONE try per dim: a fault leaves that dim as today and logs ONE WARNING (the
# exception type only). _DIM_TRUTH_RANGE_RE is a module global read at call time and
# called only through .search.
def dim_winner_truth_enabled() -> bool:
    """INC-RT1 S2: ENABLE_DIM_WINNER_TRUTH, read per call (the house idiom)."""
    return os.getenv("ENABLE_DIM_WINNER_TRUTH", "false").strip().lower() in ("true", "1", "yes", "on")


# INC-PCT1 PRICE PERCENT TRUTH (ENABLE_PRICE_PCT_TRUTH, default OFF). The switch is read ONCE per
# compute_scores call and nowhere else; the decision rides on the result as `price_basis` (raw or
# per_ml) and the price row, the value row and the factual verdict follow that stamp. OFF: no stamp,
# every output byte-identical.
def price_pct_truth_enabled() -> bool:
    """INC-PCT1: ENABLE_PRICE_PCT_TRUTH, read per call (the house idiom)."""
    return os.getenv("ENABLE_PRICE_PCT_TRUTH", "false").strip().lower() in ("true", "1", "yes", "on")


def pair_price_basis(products, category) -> dict:
    """INC-PCT1: the pair's price basis. {"mode": "per_ml", "sizes_ml": [sa, sb], "amounts": [pa, pb]}
    when exactly two products of the canonical category fragrances each carry a dict price with
    float(amount) > 0 that is not marked unavailable, the two currencies are the same non-empty code
    (strip, upper), each price carries a known size (the INC-RT1 reader's order: the price's own
    size_ml, else listing_size_ml of the price; never the typed size, the name or specs.volume) and
    the two sizes differ; else {"mode": "raw"}. Amounts are floats and sizes ints, in slot order."""
    from app.services.price_service import _sz_valid_size_ml, listing_size_ml

    if not isinstance(products, (list, tuple)) or len(products) != 2 or category != "fragrances":
        return {"mode": "raw"}
    amounts, currencies, sizes = [], [], []
    for product in products:
        price = product.get("price") if isinstance(product, dict) else None
        if not isinstance(price, dict) or price.get("unavailable") is True:
            return {"mode": "raw"}
        try:
            amount = float(price["amount"])
        except (KeyError, TypeError, ValueError):
            return {"mode": "raw"}
        if not amount > 0:
            return {"mode": "raw"}
        currency = price.get("currency")
        currency = currency.strip().upper() if isinstance(currency, str) else ""
        size = _sz_valid_size_ml(price.get("size_ml"))
        if size is None:
            size = listing_size_ml(price)
        if not currency or size is None:
            return {"mode": "raw"}
        amounts.append(amount)
        currencies.append(currency)
        sizes.append(size)
    if currencies[0] != currencies[1] or sizes[0] == sizes[1]:
        return {"mode": "raw"}
    return {"mode": "per_ml", "sizes_ml": sizes, "amounts": amounts}


def _pct1_per_ml_sizes(products, price_basis):
    """INC-PCT1 (the per-ml view of the price and value rows): the stamped sizes [sa, sb] when the
    stamp is per_ml, both stamped sizes are valid ints and both shown amounts (float of each
    price's amount) equal the stamped amounts exactly; else None (raw: a stamp that no longer
    describes the shown prices is never used for per-ml text)."""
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


def _pct1_plain(value) -> str:
    """INC-PCT1: a Decimal printed without trailing zeros ("4.95", "4", "0.5")."""
    return format(value.normalize(), "f")


def _pct1_price_row(a, b, pa, pb, sizes) -> tuple:
    """INC-PCT1: (score_a, score_b, delta_text) of the price row in the per-ml view. The cheaper side
    is the lower per-ml amount (cross-multiplied: pa * sb <= pb * sa means slot 0, as pa <= pb does in
    the raw row); the scores come from the per-ml ratio exactly as the raw row's; the caption is the
    gap per 100 ml in the cheaper side's currency (Decimal of each amount, 0.01 ROUND_HALF_UP)."""
    from decimal import Decimal, ROUND_HALF_UP

    sa, sb = sizes
    cross_a, cross_b = Decimal(str(float(pa))) * sb, Decimal(str(float(pb))) * sa
    per_ml_a, per_ml_b = float(pa) / sa, float(pb) / sb
    ratio = min(per_ml_a, per_ml_b) / max(per_ml_a, per_ml_b)
    winner_raw = 80
    loser_raw = 50 + 30 * ratio
    if cross_a <= cross_b:
        score_a, score_b = calibrate_score(winner_raw), calibrate_score(loser_raw)
    else:
        score_a, score_b = calibrate_score(loser_raw), calibrate_score(winner_raw)
    gap = (abs(cross_a - cross_b) * 100 / (sa * sb)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    currency = _get_currency(a) if cross_a <= cross_b else _get_currency(b)
    return score_a, score_b, f"{currency} {_pct1_plain(gap)} less per 100 ml"


#: INC-PCT1: the value row's words in the per-ml view (the same buckets, read on the per-ml ratio).
_PCT1_VALUE_WORDS = {
    "Comparable value": "Comparable value per ml",
    "Nearly identical value": "Nearly identical value per ml",
    "Slightly higher value here": "Slightly higher value per ml here",
    "Slightly higher value on the other side": "Slightly higher value per ml on the other side",
    "Noticeably more per dinar here": "Noticeably more value per ml here",
    "Noticeably more per dinar on the other side": "Noticeably more value per ml on the other side",
    "Substantially stronger value ratio": "Substantially stronger value per ml",
    "Substantially stronger value on the other side": "Substantially stronger value per ml on the other side",
}


def _pct1_log_basis(basis: dict) -> None:
    """INC-PCT1: the ONE INFO line of a per-ml compute_scores call, plain words (Railway filters break
    on brackets): the sizes, the slot with the lower raw amount and the slot with the lower per-ml
    amount (cross-multiplied, no division); tie when equal."""
    from decimal import Decimal

    (sa, sb), (pa, pb) = basis["sizes_ml"], basis["amounts"]
    raw_a, raw_b = Decimal(str(pa)), Decimal(str(pb))

    def lower(x, y):
        return "0" if x < y else ("1" if y < x else "tie")

    logger.info("PRICE_BASIS mode=per_ml sizes_ml=%d,%d raw_winner=%s per_ml_winner=%s",
                sa, sb, lower(raw_a, raw_b), lower(raw_a * sb, raw_b * sa))


# PCT-F1 PRICE FACTS (ENABLE_VERDICT_PRICE_FACTS, default OFF). The switch is read ONCE per compute_scores
# call and only where the INC-PCT1 stamp is present; the decision rides on the result as `price_facts` and
# build_scores_summary follows that key, never the switch. OFF, or no stamp: no key, no block, no log line;
# every output byte-identical. Prices are not scores: the block states the prices the user sees and the
# percentages between them, never a score, point or margin.
def verdict_price_facts_enabled() -> bool:
    """PCT-F1: ENABLE_VERDICT_PRICE_FACTS, read per call (the house idiom)."""
    return os.getenv("ENABLE_VERDICT_PRICE_FACTS", "false").strip().lower() in ("true", "1", "yes", "on")


def pair_price_facts(products, basis) -> tuple:
    """PCT-F1: (facts, reason) for the verdict's Price facts block. The first failing check names the reason:
    "pair" unless products is a list or tuple of exactly two dicts; "unpriced" unless each price is a dict,
    not marked unavailable, with an int or float amount (not a bool) > 0; "currency" unless both currencies
    are the same non-empty code (strip, upper); "not_shown" unless BOTH prices pass the verdict payload's own
    test, is_price_showable(full_name or name, price, the product's category, enforce_correctness=True), each
    run on a SHALLOW COPY of the price so no product dict is written. Else facts = {"mode": "raw",
    "currency": code, "amounts": [pa, pb]}; with a per_ml stamp {"mode": "per_ml", ..., "sizes_ml": the
    stamp's [sa, sb]}: plain JSON types, the amounts floats in slot order, reason "". The test is imported
    here, as pair_price_basis imports from price_service, so a test can patch the module attribute."""
    from app.services.price_service import is_price_showable

    if not isinstance(products, (list, tuple)) or len(products) != 2 or not all(
            isinstance(product, dict) for product in products):
        return None, "pair"
    amounts, currencies = [], []
    for product in products:
        price = product.get("price")
        if not isinstance(price, dict) or price.get("unavailable") is True:
            return None, "unpriced"
        amount = price.get("amount")
        if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not amount > 0:
            return None, "unpriced"
        currency = price.get("currency")
        amounts.append(float(amount))
        currencies.append(currency.strip().upper() if isinstance(currency, str) else "")
    if not currencies[0] or currencies[0] != currencies[1]:
        return None, "currency"
    for product in products:
        name = product.get("full_name") or product.get("name") or ""
        if not is_price_showable(name, dict(product["price"]), product.get("category"), enforce_correctness=True):
            return None, "not_shown"
    if isinstance(basis, dict) and basis.get("mode") == "per_ml":
        return {"mode": "per_ml", "currency": currencies[0], "amounts": amounts,
                "sizes_ml": list(basis["sizes_ml"])}, ""
    return {"mode": "raw", "currency": currencies[0], "amounts": amounts}, ""


def _pf_half_up(value) -> int:
    """PCT-F1: a Decimal rounded half up to a whole number (as response_builder._pct1_half_up)."""
    from decimal import Decimal, ROUND_HALF_UP

    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _pf_percent(value, top: bool) -> str:
    """PCT-F1: a whole percentage in words: 0 gives "under 1%"; with top, 100 gives "over 99%"; else "N%"."""
    whole = _pf_half_up(value)
    if whole == 0:
        return "under 1%"
    if top and whole >= 100:
        return "over 99%"
    return "%d%%" % whole


def _pf_shape_ok(facts) -> bool:
    """PCT-F1: facts has exactly the shape pair_price_facts stamps: mode raw or per_ml; a non-empty str
    currency; two int or float amounts > 0 (no bool); per ml also two int sizes 1..9999 that differ."""
    if not isinstance(facts, dict) or facts.get("mode") not in ("raw", "per_ml"):
        return False
    per_ml = facts["mode"] == "per_ml"
    if set(facts) != ({"mode", "currency", "amounts", "sizes_ml"} if per_ml else {"mode", "currency", "amounts"}):
        return False
    currency, amounts = facts["currency"], facts["amounts"]
    if not isinstance(currency, str) or not currency or not isinstance(amounts, (list, tuple)) or len(amounts) != 2:
        return False
    if any(isinstance(a, bool) or not isinstance(a, (int, float)) or not a > 0 for a in amounts):
        return False
    if per_ml:
        sizes = facts["sizes_ml"]
        if not isinstance(sizes, (list, tuple)) or len(sizes) != 2 or sizes[0] == sizes[1]:
            return False
        if any(isinstance(s, bool) or not isinstance(s, int) or not 1 <= s <= 9999 for s in sizes):
            return False
    return True


def _pf_block_lines(facts, names) -> list:
    """PCT-F1: the Price facts block of build_scores_summary, rendered from price_facts alone: [] unless
    names holds exactly two entries and facts has exactly the stamped shape. Amounts are
    Decimal(str(float(a))) printed by _pct1_plain; per ml each side also states its size and its amount per
    100 ml (0.01 half up, the price row's unit and rounding). The sides compare by cross products in Decimal
    (per ml a * sb against b * sa, raw a against b: the INC-PCT1 comparison); an exact tie says so; else both
    percentages with their bases, each half up to a whole number: MORE on the cheaper side's base, LESS on
    the dearer side's base. Pure ASCII; a two-space header and four-space facts, as the summary indents."""
    from decimal import Decimal, ROUND_HALF_UP

    if not isinstance(names, (list, tuple)) or len(names) != 2 or not _pf_shape_ok(facts):
        return []
    currency = facts["currency"]
    a, b = (Decimal(str(float(amount))) for amount in facts["amounts"])
    lines = ["  Price facts (the prices the user sees; these are not scores):"]
    if facts["mode"] == "per_ml":
        sa, sb = facts["sizes_ml"]
        for name, amount, size in ((names[0], a, sa), (names[1], b, sb)):
            per_100 = (amount * 100 / size).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            lines.append("    %s: %s %s for %d ml (%s %s per 100 ml)" % (
                name, currency, _pct1_plain(amount), size, currency, _pct1_plain(per_100)))
        cost_a, cost_b, basis = a * sb, b * sa, "Per ml"
    else:
        lines.append("    %s: %s %s" % (names[0], currency, _pct1_plain(a)))
        lines.append("    %s: %s %s" % (names[1], currency, _pct1_plain(b)))
        cost_a, cost_b, basis = a, b, "On the shown prices"
    if cost_a == cost_b:
        lines.append("    %s, the two cost the same." % basis)
    else:
        if cost_a > cost_b:
            dear, cheap, high, low = names[0], names[1], cost_a, cost_b
        else:
            dear, cheap, high, low = names[1], names[0], cost_b, cost_a
        more = _pf_percent(100 * (high - low) / low, False)
        less = _pf_percent(100 * (high - low) / high, True)
        lines.append("    %s, %s costs %s more than %s; %s costs %s less than %s." % (
            basis, dear, more, cheap, cheap, less, dear))
    if facts["mode"] == "per_ml":
        lines.append("    The two bottle sizes differ: compare price and value per ml, never on the bottle prices alone.")
    lines.append("    Use only these figures for any price, saving or price percentage; work out no other price percentage.")
    return lines


# The first number of a longevity fact, then optionally a hyphen, an en dash, an em dash,
# "to" or "~" and a second number (the dashes are built with chr(): ASCII source).
_DIM_TRUTH_RANGE_RE = re.compile(
    r"(\d+(?:\.\d+)?)(?:\s*(?:[" + "-" + chr(0x2013) + chr(0x2014) + r"]|to|~)\s*(\d+(?:\.\d+)?))?",
    re.I,
)


def _dim_truth_range(value) -> tuple | None:
    """(low, high) hours of a longevity fact: the range pattern's numbers (a bare number
    n is (n, n)), else the phrase map's value; None for a non-text value or no parse."""
    if not isinstance(value, str):
        return None
    match = _DIM_TRUTH_RANGE_RE.search(value)
    if match:
        low = float(match.group(1))
        return (low, float(match.group(2)) if match.group(2) else low)
    lowered = value.lower()
    for phrase, hours in _LONGEVITY_PHRASE_HOURS:
        if phrase in lowered:
            return (hours, hours)
    return None


def _dim_truth_canonical(value) -> bool:
    """FIX1 (M-C, narrow only): a longevity fact the range reader reads whole: not text (no
    rule reads it), no number (the phrase map), or a first range that holds every number of
    the text. A second number ("8h-10h", "8 hrs - 10 hrs", "between 8 and 10 hours", "8 hours
    to 10 hours", "8/10") is not canonical: (i), (i-c) and (i-b) then leave the dim as today."""
    if not isinstance(value, str):
        return True
    match = _DIM_TRUTH_RANGE_RE.search(value)
    return match is None or _DIM_TRUTH_RANGE_RE.search(value, match.end()) is None


def _dim_truth_trunc(hours: tuple) -> tuple:
    """A parsed range after int() at both ends (the caption's truncation)."""
    return (int(hours[0]), int(hours[1]))


def _dim_truth_hours_equal(a, b) -> bool:
    """(i) longevity: both first hours parse and both range ends are equal after int()."""
    range_a, range_b = _dim_truth_range(a), _dim_truth_range(b)
    if range_a is None or range_b is None or not _extract_hours(a) or not _extract_hours(b):
        return False
    return _dim_truth_trunc(range_a) == _dim_truth_trunc(range_b)


def _dim_truth_longer_side(a, b) -> int | None:
    """(i-c) the longer side, 0 or 1. Rule a: the truncated ranges order strictly (equal
    low ends and the larger high end, or equal high ends and the larger low end). Rule b:
    the truncated first hours differ and their float gap is under 1 h (the larger first
    hours). None when neither rule decides."""
    range_a, range_b = _dim_truth_range(a), _dim_truth_range(b)
    hours_a, hours_b = _extract_hours(a), _extract_hours(b)
    if range_a is None or range_b is None or not hours_a or not hours_b:
        return None
    (low_a, high_a), (low_b, high_b) = _dim_truth_trunc(range_a), _dim_truth_trunc(range_b)
    if low_a == low_b and high_a != high_b:
        return 0 if high_a > high_b else 1
    if high_a == high_b and low_a != low_b:
        return 0 if low_a > low_b else 1
    if int(hours_a) != int(hours_b) and abs(hours_a - hours_b) < 1.0:
        return 0 if hours_a > hours_b else 1
    return None


def _dim_truth_caption(a, b, caption):
    """(i-b) the longevity caption to ship: when `caption` is today's "Nh vs Nh" of two
    first hours equal after int() while the truncated ranges differ, both ranges, the
    larger (high, low) first, each "lo-hih" or "loh"; else `caption` unchanged."""
    range_a, range_b = _dim_truth_range(a), _dim_truth_range(b)
    hours_a, hours_b = _extract_hours(a), _extract_hours(b)
    if range_a is None or range_b is None or not hours_a or not hours_b:
        return caption
    if int(hours_a) != int(hours_b) or caption != "%dh vs %dh" % (int(hours_a), int(hours_b)):
        return caption
    trunc_a, trunc_b = _dim_truth_trunc(range_a), _dim_truth_trunc(range_b)
    if trunc_a == trunc_b:
        return caption
    first, second = sorted((trunc_a, trunc_b), key=lambda r: (r[1], r[0]), reverse=True)
    return " vs ".join(("%d-%dh" % r) if r[1] != r[0] else ("%dh" % r[0]) for r in (first, second))


def _dim_truth_sillage_equal(a, b) -> bool:
    """(i) projection: both sillage facts are text and equal after collapsing spaces and
    casefold (a blank text is no fact)."""
    if not (isinstance(a, str) and isinstance(b, str)):
        return False
    fold_a, fold_b = " ".join(a.split()).casefold(), " ".join(b.split()).casefold()
    return bool(fold_a) and fold_a == fold_b


def _dim_truth_dim(dim: dict, products_data: list) -> tuple:
    """(i), (i-c) and (i-b) on ONE longevity or projection dim of the category loop.
    Computes locals and writes them to the dim only at the end, so a fault (the caller's
    try) leaves the dim exactly as today. Returns (equalised, aligned), each 0 or 1."""
    if len(products_data) < 2:
        return 0, 0
    specs_a = (products_data[0] or {}).get("specs") or {}
    specs_b = (products_data[1] or {}).get("specs") or {}
    score_a, score_b, caption = dim.get("score_a"), dim.get("score_b"), dim.get("delta_text")
    both_real = not dim.get("was_missing_a") and not dim.get("was_missing_b")
    equalised = aligned = 0
    if dim.get("key") == "longevity":
        fact_a = specs_a.get("longevity") or specs_a.get("longevity_hours")
        fact_b = specs_b.get("longevity") or specs_b.get("longevity_hours")
        # FIX1 (M-C): a non-canonical spelling on either side leaves the dim as today.
        canonical = _dim_truth_canonical(fact_a) and _dim_truth_canonical(fact_b)
        if canonical and both_real and _dim_truth_hours_equal(fact_a, fact_b):
            score_a = score_b = round((score_a + score_b) / 2, 1)
            equalised = 1
        elif canonical:
            side = _dim_truth_longer_side(fact_a, fact_b) if both_real else None
            if (side == 0 and score_a < score_b) or (side == 1 and score_b < score_a):
                score_a, score_b = score_b, score_a
                aligned = 1
            caption = _dim_truth_caption(fact_a, fact_b, caption)
    else:
        fact_a = specs_a.get("sillage") or specs_a.get("projection")
        fact_b = specs_b.get("sillage") or specs_b.get("projection")
        if both_real and _dim_truth_sillage_equal(fact_a, fact_b):
            score_a = score_b = round((score_a + score_b) / 2, 1)
            equalised = 1
    dim["score_a"], dim["score_b"], dim["delta_text"] = score_a, score_b, caption
    return equalised, aligned


def _extract_dose(value) -> float | None:
    """Pull the first numeric dose value (IU, mg, mcg) out of a label like
    `'Vitamin D3 1000 IU'`. Falls back to plain numeric. Returns None on
    no match."""
    if not isinstance(value, str):
        return None
    match = re.search(r"(\d+(?:[\.,]\d+)?)\s*(?:IU|mg|mcg|g)\b", value, re.IGNORECASE)
    if match:
        return float(match.group(1).replace(",", "."))
    match = re.search(r"(\d+(?:[\.,]\d+)?)", value)
    return float(match.group(1).replace(",", ".")) if match else None


def _extract_dose_unit(value) -> str | None:
    """L4 cross-QA fix — pair with `_extract_dose` to render
    user-friendly delta_text. Returns the unit string with canonical
    casing (`'IU'`, `'mg'`, `'mcg'`, `'g'`) or None on no match."""
    if not isinstance(value, str):
        return None
    match = re.search(r"\d+(?:[\.,]\d+)?\s*(IU|mg|mcg|g)\b", value, re.IGNORECASE)
    if not match:
        return None
    raw = match.group(1)
    # Canonical casing: IU upper, mg/mcg/g lower
    return "IU" if raw.upper() == "IU" else raw.lower()


def build_dimensions_v2(
    products_data: list[dict],
    scoring_result: dict,
    category: str,
    *,
    dim_truth: bool | None = None,
) -> list[dict]:
    """Build the v2 dimensions tab — 3 core dims (price/reviews/value) +
    up to 3 category-specific dims sourced from CATEGORY_DIMENSIONS.

    Lane 1 L1.3 (Bundle E): drop the electronics-only hand-coded extras
    (`_dim_dpi`, `_dim_popularity`, `_dim_build_quality`) and route ALL
    same-category comparisons through the CATEGORY_DIMENSIONS lookup so
    every category surfaces its own per-dim breakdown. Prod regression
    (2026-06-03): every category emitted only `['price','reviews','value']`
    or `['price','reviews','value','popularity']` because
    `_dim_from_category_lookup` read the wrong path inside `scoring_result`.

    INC-RT1 (ENABLE_DIM_WINNER_TRUTH, default OFF): `dim_truth` None reads the switch
    here, per call (_build_scoring_v2 hands in its one read). ON: (i), (i-c) and (i-b)
    in the category loop (_dim_truth_dim) and (iii) in the winner loop; ONE INFO line
    DIM_TRUTH per call that equalised, limited or aligned a dim.
    """
    if dim_truth is None:
        dim_truth = dim_winner_truth_enabled()
    truth_counts = {"equalised": 0, "limited": 0, "aligned": 0}
    # Bundle D A.6.3 — pass is_cross_tier so _dim_value can prefix its
    # delta_text with cross-tier framing when products span price tiers.
    is_cross_tier = bool(scoring_result.get("is_cross_tier", False))
    # INC-PCT1: the price basis compute_scores stamped (kept only when a dict); the price and value
    # rows follow the stamp, never the switch.
    price_basis = scoring_result.get("price_basis")
    if not isinstance(price_basis, dict):
        price_basis = None
    dims: list[dict] = [
        _dim_price(products_data, price_basis=price_basis),
        _dim_reviews(products_data),
        _dim_value(products_data, is_cross_tier=is_cross_tier, price_basis=price_basis),
    ]
    # KEYSTONE FIX: canonicalize both product categories AND the passed-in
    # `category` so a capital-cased / synonym category ("Fragrances") routes to
    # its own per-dim breakdown instead of the generic price/reviews/value-only
    # set. same_category compares the canonical forms so "Fragrances" vs
    # "fragrances" still counts as same-category.
    cat_a = canonicalize_category(products_data[0].get("category"))
    cat_b = canonicalize_category(products_data[1].get("category"))
    category = canonicalize_category(category)
    same_category = cat_a == cat_b
    if same_category and category in CATEGORY_DIMENSIONS:
        # CATEGORY_DIMENSIONS[category] is exactly 6 keys; pick the first
        # 5 that aren't already covered by the core price/reviews/value
        # builders so the v2 tab caps at 8 rows total (3 core + 5
        # contextual). S2 I3.4 (Decision A, 2026-06-11) raised the cap
        # 6→8 so electronics surfaces ecosystem + futureproof rows.
        core_covered = {"price", "value", "reviews"}
        added = 0
        for dim_key in CATEGORY_DIMENSIONS[category]:
            if added >= 5:
                break
            # Strip the `_score` suffix to compare against the core keys.
            public = dim_key[:-6] if dim_key.endswith("_score") else dim_key
            if public in core_covered:
                continue
            if any(c in dim_key for c in ("value_", "_value_")):
                # Category-specific value proxies (e.g. perf_value_score,
                # serving_value_score) are already represented by _dim_value.
                continue
            dim = _dim_from_category_lookup(dim_key, scoring_result, products_data)
            if dim is not None:
                if dim_truth and dim.get("key") in ("longevity", "projection"):
                    # INC-RT1 (i), (i-c), (i-b): ONE try per dim; a fault leaves it as today.
                    try:
                        equalised, aligned = _dim_truth_dim(dim, products_data)
                        truth_counts["equalised"] += equalised
                        truth_counts["aligned"] += aligned
                    except Exception as exc:  # noqa: BLE001 -- the dim ships as today
                        logger.warning("DIM_TRUTH dim skipped: %s", type(exc).__name__)
                dims.append(dim)
                added += 1
    # Bundle C § 2h A.4.9 — silent dim omission. Any dim that escapes
    # an upstream builder with score_a is None AND score_b is None gets
    # silently omitted here so the frontend never sees a phantom row.
    dims = [
        d for d in dims
        if not (d.get("score_a") is None and d.get("score_b") is None)
    ]
    # F2.4 — emit the authoritative per-dim winner (0 | 1 | None) the
    # frontend Dimension.winner contract expects. No `_dim_*` builder set
    # this, so on prod every scoring_v2.dimensions[i].winner was None and
    # DimensionBars fell back to a score heuristic. Derive it from each
    # dim's own scores + confidence, sub-threshold → None (no phantom tie).
    # S2 I3.5 — pass the per-side was_missing markers (set by
    # _dim_from_category_lookup; absent → False for the core builders, which
    # already gate missing data via confidence='low') so a one-sided-missing
    # dim never crowns a winner (Decision B: no false certainty).
    for d in dims:
        d["winner"] = _dim_winner(
            d.get("score_a"),
            d.get("score_b"),
            d.get("confidence"),
            was_missing_a=bool(d.get("was_missing_a", False)),
            was_missing_b=bool(d.get("was_missing_b", False)),
        )
        if dim_truth:
            # INC-RT1 (iii): a non-core dim with exactly one side's signal missing is
            # limited data (its scores and its None winner unchanged); its own try.
            try:
                if not d.get("is_core") and (
                        bool(d.get("was_missing_a", False)) != bool(d.get("was_missing_b", False))):
                    d["caption_key"] = "limited_data"
                    truth_counts["limited"] += 1
            except Exception as exc:  # noqa: BLE001 -- the dim ships as today
                logger.warning("DIM_TRUTH dim skipped: %s", type(exc).__name__)
        # Internal-only markers — strip before the dict ships in the response
        # so the frontend Dimension contract stays clean (winner already
        # encodes the suppression decision).
        d.pop("was_missing_a", None)
        d.pop("was_missing_b", None)
    if dim_truth and any(truth_counts.values()):
        logger.info(
            "DIM_TRUTH equalised=%d limited=%d aligned=%d",
            truth_counts["equalised"], truth_counts["limited"], truth_counts["aligned"],
        )
    return dims[:8]


def count_missing_dim_cells(
    scoring_result: dict,
    category: str,
) -> dict:
    """S2 I3.6 — count the MISSING_SCORE dimension cells across BOTH
    products' per-dim breakdowns. The KPI dial for Ahmed's Decision B
    ("no missing data, no false certainty"): the Tier-3 spec-synthesis
    fallback FILLS gaps and the render suppression HIDES one-sided ones,
    but neither is measurable unless the gaps are counted.

    Counts the genuine data gap BEFORE display omission — build_dimensions_v2
    silently drops both-sided-missing dims, so counting the post-omission
    dimensions[] would under-report. Mirrors compute_dimension_winners'
    dim selection + `breakdown.get(dim, MISSING_SCORE)` default exactly so
    a "missing cell" here is the same gap that surfaces as a winner of
    "N/A" there.

    Returns {"count": int, "total": int, "fraction": float}.
    `total` is len(dims) * 2 (both products); `fraction` is count/total,
    0.0 when total == 0 (fewer than 2 products, or empty result).
    """
    scores = (scoring_result or {}).get("scores", {}) or {}
    b0_dict = scores.get("product_0") or {}
    b1_dict = scores.get("product_1") or {}
    # Fewer than 2 products → no cells to examine.
    if not b0_dict or not b1_dict:
        return {"count": 0, "total": 0, "fraction": 0.0}

    cat = category if category in CATEGORY_DIMENSIONS else "other"
    b0 = b0_dict.get("breakdown", {}) or {}
    b1 = b1_dict.get("breakdown", {}) or {}

    dims = CATEGORY_DIMENSIONS[cat]
    # Same fallback as compute_dimension_winners: if the breakdown keys
    # don't match the category dims, examine whatever keys are present so a
    # mis-tagged category still measures real gaps.
    if b0 and not any(d in b0 for d in dims):
        dims = list(b0.keys())

    # S3 L3 v2 [gate finding B — FOURTH site] — when the product carries an
    # explicit `missing_data` list (the real compute_scores shape), it is the
    # AUTHORITATIVE gap source. A breakdown value of EXACTLY 50.0 that is NOT in
    # missing_data is a genuine score (2.5★ review → _normalize_review=50.0; 0.5
    # reliability/popularity → _normalize_direct=50.0), NOT a gap — counting it
    # via `== MISSING_SCORE` value-equality INFLATED this very KPI dial that
    # Ahmed reads for "no missing data, no false certainty". Fall back to
    # value-equality + key-absence only for the legacy/synthetic shape that
    # predates missing_data (preserves the existing synthetic-result contract).
    # Distinguish "key present and None" (real shape: no gaps) from "key absent"
    # (legacy/synthetic shape) via a sentinel default — they would both read as
    # None otherwise and the real no-gap case would wrongly fall back to value-
    # equality. In the real compute_scores shape `missing_data` is ALWAYS a key
    # (a list, or None when no dim was missing); the legacy synthetic shape omits
    # it entirely.
    _ABSENT = object()
    md0 = b0_dict.get("missing_data", _ABSENT)
    md1 = b1_dict.get("missing_data", _ABSENT)

    def _cell_missing(breakdown: dict, md, dim: str) -> bool:
        if md is not _ABSENT:
            # Authoritative (real shape, md is a list or None): flagged missing,
            # OR genuinely absent from the breakdown. A present 50.0 not in the
            # list is a REAL score, never a gap.
            md_set = md or ()
            return (dim in md_set) or (dim not in breakdown)
        # Legacy/synthetic (no missing_data key): the sentinel value / key-absence.
        return breakdown.get(dim, MISSING_SCORE) == MISSING_SCORE

    count = 0
    for dim in dims:
        if _cell_missing(b0, md0, dim):
            count += 1
        if _cell_missing(b1, md1, dim):
            count += 1

    total = len(dims) * 2
    fraction = (count / total) if total else 0.0
    return {"count": count, "total": total, "fraction": round(fraction, 4)}
