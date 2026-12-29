"""
Image Comparison Routes - Camera/photo-based product identification and comparison

Endpoints:
  POST /api/v1/image/identify  — Identify products from 1-4 images
    - 1 product found: returns product info, frontend asks for second
    - 2+ products found: auto-runs full comparison via structured_comparison_service
"""
import hashlib
import logging
import os
import time
import uuid
from pathlib import Path
from typing import List, Optional, Dict

from fastapi import APIRouter, UploadFile, File, HTTPException, Query, Depends, Request

from app.services.openai_service import (
    identify_products,
    public_vision_products,
    vision_identity_v2_enabled,
)
# B1 (S80, ENABLE_RESULT_STATUS_METADATA): the camera timings stamp and the status message.
from app.services.result_gate import stamp_camera_stage_timings
# S81-20 RESULT-GATE (ENABLE_RESULT_GATE): the camera gate through the module attribute
# (R-S20-30), so a recorder on result_gate.camera_gate_reason sees the route call.
from app.services import result_gate as _rg
from app.services.sentry_service import capture_result_status
from app.services import compare_runs as _compare_runs  # S81-22: ENABLE_COMPARE_RUN_LEDGER, read inside per call
# B3 (ENABLE_VISION_IDENTITY_V2): the text route's preferences read, reused for
# a signed-in scan under the flag.
from app.services.auth_service import get_user_preferences
# COST-METER (#66) CM9 / G5: the camera identify call is recorded on the
# route's OWN ledger and merged with the compare's summary.
from app.services.openai_pricing import (
    merge_openai_summaries,
    start_openai_ledger,
    summarize_openai_ledger,
)
# S81-03 (ENABLE_LLM_LEDGER_V2): the vision call joins metadata.llm; module attribute (BL4).
from app.services import llm_pricing as _llm_pricing
from app.services import llm_router as _llm_router
from app.services.structured_comparison_service import (
    LLM_UNAVAILABLE_FRIENDLY_MESSAGE,
    StructuredComparisonService,
)
from app.services.api_budget_service import (
    LLMUnavailableError,
    _openai_failure_is_transient,
)
from app.api.auth_routes import get_optional_user
from app.services.database_service import log_search, save_comparison, search_log_truth_enabled
from app.services.feedback_service import save_comparison_and_track_cohort
from app.middleware.rate_limiter import limiter
from app.services.usage_service import (
    anon_usage_gate_enabled,
    valid_device_fingerprint,
    check_anon_usage_allowed,
    record_anon_comparison,
    consume_comparison_credit,
    refund_comparison_credit,
    refund_anon_comparison_credit,
    record_lifetime_comparison,
    device_quota_kwargs,  # S81-09: {} with ENABLE_DEVICE_DAILY_QUOTA OFF
    usage_limit_extras,  # S81-09: {} for every base consume result
    compare_attempt_check,  # INC-SEC-2: None with ENABLE_COMPARE_ATTEMPT_CAP OFF
)
# W2-1: ONE definition of the flag for the whole unit (see the helper's
# docstring). image_routes/url_routes deliberately do not re-parse the env.
from app.api.text_routes import paid_route_metering_enabled
# U13: the paid-route guard, ONE definition in text_routes (R7).
from app.api.text_routes import require_paid_route_user
# W4-13: the search_logs row builders + the flag-2 splat, one definition each.
from app.api.text_routes import (
    _log_cost_value,
    _partial_log_note,
    _search_log_synthetic_kwargs,
)
from app.utils import typed_text
from app.utils.async_utils import fire_and_forget
# S81-10 FRAGRANCE-ONLY-GATE (ENABLE_FRAGRANCE_ONLY_GATE): the camera's budget read and
# the rules on the identified names (a stdlib-only module, module attribute access).
from app.services import category_gate as _category_gate
# S81-18 KB-FIRST-SERVE (ENABLE_KB_FIRST_SERVE): the X-Client-Capabilities reader of the
# camera compare call (module attribute; flag OFF = one env read, no keyword passed).
from app.services import kb_serve as _kb_serve

logger = logging.getLogger(__name__)

# R-METER (W2-1b, M13-26 class, UNFLAGGED): the ONLY value the camera route
# ever sends in place of a code-less unsuccessful comparison's `error`.
# compare_from_text's generic except-branch returns `{success: False,
# error: str(e)}`, and str(e) of an OpenAI client error carries the masked key
# tail, org and quota text -- so that string must never reach the client.
CAMERA_UNSUCCESSFUL_CONSTANT_ERROR = "comparison unavailable"


def _camera_log_cost(result, vision_cost) -> float:
    """W4-13 T6 (ruling C9 + R3), three rungs, total over any input (C3):
      1. top-level `total_cost` (finite, >= 0) + vision_cost -- no double count;
      2. else `metadata.total_cost` AS-IS (this route already added vision);
      3. else vision_cost alone (the vision call was paid; never 0.0 when it
         is known)."""
    v = _log_cost_value(vision_cost) or 0.0
    top = _log_cost_value(result.get("total_cost")) if isinstance(result, dict) else None
    if top is not None:
        return round(top + v, 6)
    md = result.get("metadata") if isinstance(result, dict) else None
    m = _log_cost_value(md.get("total_cost")) if isinstance(md, dict) else None
    if m is not None:
        return m
    return round(v, 6)


def camera_failure_envelope_enabled() -> bool:
    """True iff an UNSUCCESSFUL camera comparison is served as a failure
    envelope instead of today's `action: "comparison"` body
    (R-METER W2-1b, `ENABLE_CAMERA_FAILURE_ENVELOPE`, default OFF).

    Flag OFF: the pre-OTA client (97b5f15) keeps receiving exactly today's
    body for a `success: False` result -- the result dict plus the camera
    metadata and `action: "comparison"` (only a code-less result's `error`
    value is replaced, unflagged, by `CAMERA_UNSUCCESSFUL_CONSTANT_ERROR`).
    Flag ON: the route returns the same `action: "comparison_failed"`
    envelope exit 6 already ships (so the client's existing
    fall-back-to-text branch handles it), carrying the result's own `code`.

    Read PER CALL from `os.getenv` so Railway flips it without a restart.
    """
    return os.getenv("ENABLE_CAMERA_FAILURE_ENVELOPE", "").strip().lower() in (
        "true", "1", "yes", "on",
    )


def camera_reader_words_enabled() -> bool:
    """PHOTO-2 (ENABLE_CAMERA_READER_WORDS, default OFF), the house idiom, read once per
    request: the words the photo reader writes where it read nothing are not used."""
    return os.getenv("ENABLE_CAMERA_READER_WORDS", "false").strip().lower() in (
        "true", "1", "yes", "on",
    )


def _read_text(value) -> str:
    """PHOTO-2: a text of the photo reader; "" for a placeholder word of the result gate and
    for anything that is not a text."""
    if not isinstance(value, str) or " ".join(value.split()).casefold() in _rg.PLACEHOLDERS:
        return ""
    return value


def _read_products(items) -> list:
    """PHOTO-2: the items of a photo whose name was read, each with the house that was read
    or "", and without a size that is not a text."""
    kept = []
    for item in items:
        name = _read_text(item.get("name"))
        if not name:
            continue
        item = {**item, "brand": _read_text(item.get("brand")), "name": name}
        if not isinstance(item.get("size_or_count"), str):
            item["size_or_count"] = None
        kept.append(item)
    return kept


def _camera_failure_envelope(result: Dict, request: Request, products: list,
                             vision_cost) -> Dict:
    """The body an UNSUCCESSFUL comparison gets under
    ENABLE_CAMERA_FAILURE_ENVELOPE: exit 6's `comparison_failed` shape (the
    client already branches on it and falls back to text compare), carrying
    the result's own `code` -- INTERNAL_ERROR for a code-less failure, whose
    `error` is the constant, never str(e)."""
    code = result.get("code")
    envelope = {
        "success": False,
        "action": "comparison_failed",
        "error": result.get("error") if code else CAMERA_UNSUCCESSFUL_CONSTANT_ERROR,
        "code": code or "INTERNAL_ERROR",
        "request_id": getattr(request.state, "request_id", "unknown"),
        "products": products,
        "vision_cost": vision_cost,
        "message": "Products identified but comparison failed. You can compare them via text.",
    }
    if result.get("layer"):
        envelope["layer"] = result["layer"]
    return envelope


async def _camera_user_preferences(user_id) -> Optional[Dict]:
    """B3 (ENABLE_VISION_IDENTITY_V2): the text route's preferences rule for a
    signed-in scan -- the stored preferences only when the read succeeded and
    `preferences_completed` is set, else None. Fail-soft: a raising read logs
    one WARNING carrying the exception TYPE only and returns None, so a scan
    loses the personalisation, never the comparison."""
    try:
        prefs_result = await get_user_preferences(user_id)
    except Exception as e:  # noqa: BLE001
        logger.warning("[IMAGE] preferences read failed: %s", type(e).__name__)
        return None
    if (
        isinstance(prefs_result, dict)
        and prefs_result.get("success")
        and prefs_result.get("preferences_completed")
    ):
        return prefs_result.get("preferences")
    return None

# Supported image MIME types for OpenAI Vision
SUPPORTED_MIME_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}


def _detect_mime_type(content: bytes, fallback: str = "image/jpeg") -> str:
    """Detect image MIME type from magic bytes."""
    if len(content) >= 2 and content[:2] == b"\xff\xd8":
        return "image/jpeg"
    if len(content) >= 8 and content[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image/webp"
    if len(content) >= 6 and content[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    # HEIC/HEIF detection: ftyp box with heic/heix/hevc/mif1 brand
    if len(content) >= 12 and content[4:8] == b"ftyp":
        brand = content[8:12]
        if brand in (b"heic", b"heix", b"hevc", b"mif1"):
            return "image/heic"
    return fallback


router = APIRouter(prefix="/api/v1/image", tags=["image-comparison"])

# Temp dir for uploaded images (cleaned up after each request)
TEMP_DIR = Path("temp_uploads")
TEMP_DIR.mkdir(exist_ok=True)


@router.post("/identify", dependencies=[Depends(require_paid_route_user)])
@limiter.limit("10/minute")
async def identify_and_compare(
    request: Request,
    images: List[UploadFile] = File(..., description="1-4 product images"),
    region: str = Query("bahrain", description="Region for price search"),
    nocache: bool = Query(False, description="Bypass price/spec cache"),
    user: Optional[Dict] = Depends(get_optional_user),
):
    """
    Identify products from uploaded images, then compare if 2+ found.

    Returns one of:
      - action="need_second_product" + products[] (1 product identified)
      - action="comparison" + full ComparisonResult (2+ products identified)
      - action="error" (0 products or processing failure)
    """
    logger.info(f"[IMAGE] Received {len(images)} image(s) for identification")
    start_time = time.time()
    # B1 (S80): the three walls (clock reads only; written to the body under the flag).
    vision_ms = vision_moderation_ms = compare_ms = None

    # M13-03: anonymous freemium gate (dark, ENABLE_ANON_USAGE_GATE default OFF).
    # /image/identify runs a paid Vision call + a full comparison for anonymous
    # callers with no tier check. With the flag ON we meter anonymous callers by
    # their (regex-validated) X-Device-Fingerprint before the Vision call.
    # Flag-OFF (or an authenticated caller) leaves device_fp None -> byte-identical.
    device_fp = None
    # R-METER (W2-1d): True only when the anon gate actually DEBITED a credit
    # AND ENABLE_PAID_ROUTE_METERING is ON -- then each non-delivery exit
    # below gives it back via `_refund_anon_credit`. Metering OFF keeps today's
    # anon accounting exactly (debit at the gate, no refund anywhere).
    anon_credit_refundable = False
    anon_consumed_keys = None
    if anon_usage_gate_enabled() and not user:
        device_fp = valid_device_fingerprint(request.headers.get("x-device-fingerprint"))
        if device_fp:
            usage_check = await check_anon_usage_allowed(device_fp)
            if not usage_check["allowed"]:
                raise HTTPException(
                    status_code=429,
                    detail={
                        "error": f"Comparison limit reached ({usage_check['reason']})",
                        "code": "USAGE_LIMIT",
                        "tier": usage_check["tier"],
                        "remaining": usage_check["remaining"],
                    },
                )
            if paid_route_metering_enabled() and usage_check.get("consumed", False):
                anon_credit_refundable = True
                anon_consumed_keys = usage_check.get("consumed_keys")

    # Validate image count
    if len(images) < 1:
        raise HTTPException(status_code=400, detail="At least 1 image is required.")
    if len(images) > 4:
        raise HTTPException(status_code=400, detail="Maximum 4 images allowed.")

    # Read and validate images
    image_data_list = []
    for i, img in enumerate(images):
        content = await img.read()

        if len(content) == 0:
            raise HTTPException(status_code=400, detail=f"Image {i+1} is empty.")
        if len(content) > 10 * 1024 * 1024:
            raise HTTPException(status_code=400, detail=f"Image {i+1} exceeds 10MB limit.")

        # Detect MIME type from magic bytes, fall back to upload header
        content_type = _detect_mime_type(content, img.content_type or "image/jpeg")

        if content_type not in SUPPORTED_MIME_TYPES:
            raise HTTPException(
                status_code=400,
                detail=f"Image {i+1} has unsupported format ({content_type}). "
                       f"Please use JPEG, PNG, WebP, or GIF."
            )

        image_data_list.append({"bytes": content, "mime_type": content_type})
        logger.info(f"[IMAGE]   Image {i+1}: {len(content)} bytes, {content_type}")

    # W2-1 (MB-RECONCILE-01): the AUTHENTICATED freemium gate, mirroring
    # `text_routes.text_compare` (`:193`). This route runs a paid GPT-4o Vision
    # call AND a full comparison for a signed-in user with NO tier check at all
    # -- the M13-03 anon gate above is a different, default-OFF,
    # fingerprint-keyed path that explicitly no-ops when `user` is truthy.
    #
    # Placed AFTER image validation and BEFORE the Vision call: the five 400s
    # above are pre-gate (nothing reserved, nothing to refund), and everything
    # paid is below. Flag OFF: `consume_comparison_credit` is never called and
    # `_refund_reserved_credit` is a no-op, so with the attempt cap off the route is byte-identical.
    usage_user_id = user.get("id") if user else None
    usage_consumed = False
    usage_consumed_keys = None  # S81-20: the consume's keys, exactly as returned
    _refund_state = {"done": False}

    def _refund_reserved_credit(label: str, consumed_keys=None) -> None:
        """Give the gate-reserved credit back, AT MOST ONCE per request.

        The double-charge trap this closes: the routine "one bottle in frame"
        exit and the two "bad photo" exits are the ones a real user hits, so a
        MISSING refund burns a free comparison for no product -- while a refund
        that fires twice on one request silently grants a credit. The
        `_refund_state` latch makes the second call a no-op, so every exit can
        refund unconditionally without auditing what ran before it.
        """
        if not usage_consumed or not usage_user_id or _refund_state["done"]:
            return
        _refund_state["done"] = True
        if consumed_keys is None:
            fire_and_forget(refund_comparison_credit(usage_user_id), label=label)
        else:
            # S81-20: the keyed refund of a result-gate refusal (R-S20-22).
            fire_and_forget(refund_comparison_credit(usage_user_id, consumed_keys), label=label)

    _anon_refund_state = {"done": False}

    def _refund_anon_credit(label: str) -> None:
        """R-METER (W2-1d): give the ANON gate's debited credit back, at most
        once per request, on a non-delivery exit. `refund_anon_comparison_credit`
        had no caller at all, so under ENABLE_PAID_ROUTE_METERING every failed
        anonymous camera attempt burned a free credit for nothing. Only armed
        when the gate debited AND metering is ON (`anon_credit_refundable`).

        Deliberately NOT wired (recorded follow-ups for issue #128): the five
        image-validation 400s above -- the anon debit happens BEFORE them -- and
        the moderation-exception re-raise.
        """
        if not anon_credit_refundable or not device_fp or _anon_refund_state["done"]:
            return
        _anon_refund_state["done"] = True
        fire_and_forget(
            refund_anon_comparison_credit(device_fp, anon_consumed_keys), label=label
        )

    # S81-10 (ENABLE_FRAGRANCE_ONLY_GATE, read first; the admin-key path is never
    # gated): the refusal budget BEFORE the consume and the paid vision call, whatever
    # the metering state; a spent budget is the review-safe action "error" body, never
    # billed. The subject is computed once here for the post-vision rules below.
    _gate_on = (_category_gate.fragrance_only_gate_enabled()
                and not getattr(request.state, "paid_route_admin", False))
    _gate_subject = None
    if _gate_on:
        _gate_subject = _category_gate.budget_subject(user)
        _gate_spent = await _category_gate.budget_state_async(_gate_subject)
        if _gate_spent is not None:
            _category_gate.log_budget_spent("image")
            _refund_anon_credit("usage_refund.image.anon.refusal_budget")
            return _category_gate.camera_budget_body(*_gate_spent)

    if paid_route_metering_enabled() and usage_user_id:
        usage_check = await consume_comparison_credit(
            usage_user_id, user.get("access_token", ""), **device_quota_kwargs()
        )
        if not usage_check["allowed"]:
            raise HTTPException(
                status_code=429,
                detail={
                    "error": f"Comparison limit reached ({usage_check['reason']})",
                    "code": "USAGE_LIMIT",
                    "tier": usage_check["tier"],
                    "remaining": usage_check["remaining"],
                    **usage_limit_extras(usage_check),
                },
            )
        usage_consumed = usage_check.get("consumed", False)
        usage_consumed_keys = usage_check.get("consumed_keys")
    elif usage_user_id:
        # INC-SEC-2 (ENABLE_COMPARE_ATTEMPT_CAP, read first inside the check): with metering
        # OFF one attempt per signed-in camera compare, before the vision call (no credit
        # is taken here); at the cap the same 429 USAGE_LIMIT envelope answers.
        attempt_refusal = await compare_attempt_check(usage_user_id)
        if attempt_refusal is not None:
            raise HTTPException(
                status_code=429,
                detail={
                    "error": f"Comparison limit reached ({attempt_refusal['reason']})",
                    "code": "USAGE_LIMIT",
                    "tier": attempt_refusal["tier"],
                    "remaining": attempt_refusal["remaining"],
                },
            )

    # Step 1: Vision identification (single GPT call for all images)
    # COST-METER (#66) CM9: identify runs BEFORE the compare binds its own
    # fresh ledger, so this route keeps ITS OWN list (G5) and merges the two
    # summaries into metadata.openai once the compare has returned.
    vision_ledger = start_openai_ledger()
    # S81-06 (F1-9 / R-S06-10): the camera scope (llm ledger + escalation count)
    # in the parent task before the vision call; every role flag OFF binds nothing.
    camera_scope = _llm_router.bind_request_scope()
    try:
        # S81-06 (R-S06-5 / GC-5): a request ANY reached role would refuse is
        # refused BEFORE the paid vision call, through this exit's coded 503 and
        # both refunds. Every role flag OFF: five getenv reads.
        if _llm_router.camera_refuses_for_consent():
            raise _llm_router.ConsentUpdateRequiredError()
        # CAM-2: a Claude-bound photo needs V2 ON and the vision_anthropic capability,
        # else this exit's coded 503 and both refunds (inert while the vision role is OFF).
        if _llm_router.camera_vision_gate_refuses(request, vision_identity_v2_enabled):
            raise _llm_router.VisionCapabilityRequiredError()
        _t_vision = time.perf_counter()
        vision_result = await identify_products(image_data_list)
        vision_ms = int((time.perf_counter() - _t_vision) * 1000)
    except Exception as e:
        # S81-06 (GC-3) + S81-04c (R-04C-1): an LLMUnavailableError (or a subclass) logs at
        # WARNING by type in every flag state; any other exception keeps the base ERROR line.
        # The elif duplicates the WARNING body on purpose: the any_role_enabled() read stays
        # the arm's first statement (R-04C-4 / R-04C-13, stated limit L3).
        if _llm_router.any_role_enabled() and isinstance(e, LLMUnavailableError):
            logger.warning("[IMAGE] Vision call failed: %s", type(e).__name__)
        elif isinstance(e, LLMUnavailableError):
            logger.warning("[IMAGE] Vision call failed: %s", type(e).__name__)
        else:
            logger.error(f"[IMAGE] Vision call failed: {e}")
        # Non-delivery exit 1 of 6.
        _refund_reserved_credit("usage_refund.image.vision_exception")
        _refund_anon_credit("usage_refund.image.anon.vision_exception")
        # S69 U7 R4 (unflagged): an LLM OUTAGE is not a server crash. When the
        # failure is one the preflight breaker itself calls transient (429 incl.
        # insufficient_quota, connection/timeout, 5xx -- the breaker's own
        # classifier) or the breaker refused dispatch (LLMUnavailableError),
        # ship the SAME 503 envelope the text route ships
        # (text_routes._surface_comparison_failure): code LLM_UNAVAILABLE +
        # the constant friendly copy. str(e) never reaches the wire. Anything
        # else keeps the 500 literal below.
        if isinstance(e, LLMUnavailableError) or _openai_failure_is_transient(e):
            raise HTTPException(
                status_code=503,
                detail={"code": "LLM_UNAVAILABLE", "error": LLM_UNAVAILABLE_FRIENDLY_MESSAGE},
            )
        raise HTTPException(status_code=500, detail="Image analysis failed. Please try again.")

    typed_text.note_names(vision_result.get("products"))  # LOG-RED-2: the photos' names
    if vision_result.get("error"):
        # U8d R8: an ERROR line outside any except arm is a Sentry event the
        # hook cannot match -- a constant template, no model output.
        logger.error("[IMAGE] Vision parse error")
        if vision_result.get("raw_response"):
            logger.debug(f"[IMAGE] Raw response (server-only): {vision_result['raw_response']}")
        # Non-delivery exit 2 of 6.
        _refund_reserved_credit("usage_refund.image.vision_parse_error")
        _refund_anon_credit("usage_refund.image.anon.vision_parse_error")
        return {
            "success": False,
            "action": "error",
            "error": "Could not identify products in the image. Please try a clearer photo.",
            "vision_cost": vision_result.get("cost", 0),
        }

    # L4 content safety — moderate vision output BEFORE compare flow. If a
    # vision-identified product trips moderation (weapons / adult / etc),
    # return the existing graceful 'need_second_product' shape so the frontend
    # renders "Sharper match coming up" copy. Failing open on moderation API
    # exception per Build Principle #4.
    # Spec ref: docs/superpowers/specs/2026-05-17-bundle-b-two-input-ux-design.md sec 5.2.
    import hashlib as _hashlib
    from app.services.content_safety_service import get_content_safety_service
    from app.services.audit_service import log_content_blocked

    _safety = get_content_safety_service()
    # W2-1: this is the ONE external call in the window between the vision
    # try/except above and the comparison try/except below, so before the gate
    # existed nothing here could cost anything. Now a raise would leave the
    # gate-reserved credit consumed with no product delivered, so refund and
    # re-raise -- `_refund_reserved_credit` is latched, so this can never
    # double-refund alongside the exits that follow. (Residual, deliberate and
    # narrow: a raise in the PURE-PYTHON parsing between here and the next try
    # is not covered; closing that needs a ~170-line re-indent of a live route,
    # which is not worth the regression risk inside a clean comm gate.)
    try:
        _t_moderation = time.perf_counter()
        _l4 = await _safety.moderate_vision_output(vision_result)
        vision_moderation_ms = int((time.perf_counter() - _t_moderation) * 1000)
    except Exception:
        _refund_reserved_credit("usage_refund.image.moderation_exception")
        raise
    if not _l4.allowed:
        _hash_input = " ".join(
            f"{p.get('brand', '')} {p.get('name', '')}".strip()
            for p in vision_result.get("products", [])
        )
        # Bundle D 2.B.6 WRAP: content-safety audit; silent fail = compliance gap.
        fire_and_forget(
            log_content_blocked(
                layer="vision_moderation",
                query_hash=_hashlib.sha256(_hash_input.encode("utf-8")).hexdigest(),
            ),
            label="audit.vision_moderation_blocked",
        )
        # Non-delivery exit 3 of 6.
        _refund_reserved_credit("usage_refund.image.moderation_blocked")
        _refund_anon_credit("usage_refund.image.anon.moderation_blocked")
        return {
            "success": False,
            "action": "need_second_product",
            "products": [],
            "message": "Sharper match coming up — try a clearer photo or a different product.",
            "vision_cost": vision_result.get("cost", 0),
            "code": "CONTENT_UNAVAILABLE",
            "layer": "vision_moderation",
        }

    products = vision_result.get("products", [])
    vision_cost = vision_result.get("cost", 0)

    # PHOTO-2 (ENABLE_CAMERA_READER_WORDS, ONE read per request): before anything below
    # counts, names or compares the products. OFF: one env read, nothing else.
    _words_on = camera_reader_words_enabled()
    if _words_on:
        products = _read_products(products)

    # S81-20 (ENABLE_RESULT_GATE, ONE read per request, before the size enrichment
    # below rewrites the names in place): the vision identities the placeholder rule
    # reads (R-S20-2, R-S20-24). OFF: one env read, nothing else.
    _rg_on = _rg.result_gate_enabled()
    _rg_identities = ([(p.get("brand"), p.get("name")) if isinstance(p, dict) else (None, None)
                       for p in products[:2]] if _rg_on else None)

    # Enrich product name with size_or_count if vision detected it
    # e.g., name="Vitamin D-3" + size_or_count="360 Softgels" → name="Vitamin D-3 360 Softgels"
    for p in products:
        size_or_count = p.get("size_or_count")
        if size_or_count and size_or_count.lower() not in p.get("name", "").lower():
            p["name"] = f"{p['name']} {size_or_count}".strip()

    product_names = [f"{p.get('brand', '')} {p.get('name', '')}" for p in products]
    if _words_on:  # PHOTO-2: no blank stands for a house that was not read
        product_names = [text.strip() for text in product_names]
    logger.info(f"[IMAGE] Identified {len(products)} product(s): {product_names}")

    # --- 0 products ---
    if len(products) == 0:
        # Non-delivery exit 4 of 6.
        _refund_reserved_credit("usage_refund.image.zero_products")
        _refund_anon_credit("usage_refund.image.anon.zero_products")
        return {
            "success": False,
            "action": "error",
            "error": "No products could be identified in the image(s). Try a clearer photo.",
            "vision_cost": vision_cost,
        }

    # --- 1 product ---
    if len(products) == 1:
        # S81-10 (R-S10-13): under the flag a rule-1 product answers CATEGORY_NOT_LIVE
        # (refunded; the paid vision call is counted on the budget), never the
        # take-another-photo invitation.
        if _gate_on:
            _single = _category_gate.evaluate(_category_gate.vision_texts(products), subject=_gate_subject)
            if _single.outcome == "refuse":
                _refund_reserved_credit("usage_refund.image.category_not_live")
                _refund_anon_credit("usage_refund.image.anon.category_not_live")
                await _category_gate.record_refusal_async(_gate_subject)
                _category_gate.log_refused("post_vision", _single.category, "image")
                return _category_gate.camera_refusal_body(_single.category, vision_cost)
        # Non-delivery exit 5 of 6 -- and the one an ordinary user hits most
        # often, so the refund here is what keeps a single-bottle photo free.
        _refund_reserved_credit("usage_refund.image.need_second_product")
        _refund_anon_credit("usage_refund.image.anon.need_second_product")
        return {
            "success": True,
            "action": "need_second_product",
            "products": public_vision_products(products),
            "message": f"Identified: {product_names[0]}. "
                       f"Take another photo or type a product to compare with.",
            "vision_cost": vision_cost,
        }

    # --- 2+ products: auto-compare ---
    p1 = products[0]
    p2 = products[1]
    query = f"{product_names[0]} vs {product_names[1]}"
    typed_text.note("q", query)  # LOG-RED-2
    logger.info("[COMPARE_KEY] %s", typed_text.compare_key())
    # S81-10: the rules on the two identified names BEFORE any compare work (and before
    # the VISION_IDENTITY_V2 preferences read); a rule-1 pair is refunded and counted.
    _gate_decision = None
    if _gate_on:
        _gate_decision = _category_gate.evaluate(_category_gate.vision_texts(products), subject=_gate_subject)
        if _gate_decision.outcome == "refuse":
            _refund_reserved_credit("usage_refund.image.category_not_live")
            _refund_anon_credit("usage_refund.image.anon.category_not_live")
            await _category_gate.record_refusal_async(_gate_subject)
            _category_gate.log_refused("post_vision", _gate_decision.category, "image")
            return _category_gate.camera_refusal_body(_gate_decision.category, vision_cost)
    query_hash = hashlib.sha256(query.encode("utf-8")).hexdigest()[:12]
    logger.info(f"[IMAGE] Auto-comparing: query_hash={query_hash} length={len(query)}")

    _truth = search_log_truth_enabled()
    _syn = _search_log_synthetic_kwargs(request)
    # S81-20 (R-A6, R-S20-6): the camera refusal is decided AFTER the S81-10 pair gate
    # (its CATEGORY_NOT_LIVE wins) and BEFORE the paid compare; always the action
    # 'error' body (build 3: vision_failed), never comparison_failed. Categories come
    # only from V2 _category (R-S20-39). Under the S81-10 gate the refusal is counted on
    # its budget, and a spent budget keeps the credits (R-S20-38, GC-6).
    if _rg_on:
        _s20 = _rg.camera_gate_reason(p1, p2, categories=_rg.camera_gate_categories(p1, p2),
                                      identities=_rg_identities)
        if _s20 is not None:
            _s20_spent = False
            if _gate_on:
                _s20_spent = (await _category_gate.budget_state_async(_gate_subject)) is not None
            if not _s20_spent:
                _refund_reserved_credit("usage_refund.image.result_gate",
                                        consumed_keys=usage_consumed_keys)
                _refund_anon_credit("usage_refund.image.anon.result_gate")
                if _gate_on:
                    await _category_gate.record_refusal_async(_gate_subject)
            fire_and_forget(
                log_search(query=query, input_type="camera",
                           user_id=user.get("id") if user else None,
                           products_found=product_names, success=False,
                           error_message=_rg.gate_log_message(_s20),
                           cost=round(_log_cost_value(vision_cost) or 0.0, 6),
                           duration_ms=int((time.time() - start_time) * 1000), **_syn),
                label="log_search.camera.result_gate",
            )
            logger.info("[RESULT_GATE] refused input=%s reason=%s", "camera", _s20)
            return {"success": False, "action": "error", "error": _rg.CAMERA_GATE_MESSAGE,
                    "vision_cost": vision_cost, "reason": _s20}
    try:
        service = StructuredComparisonService()
        # B3 (ENABLE_VISION_IDENTITY_V2, read here once per request): a
        # signed-in scan gets the text route's personalisation -- user_id and,
        # when completed, the stored preferences -- as CONDITIONAL kwargs, so
        # flag OFF (or an anonymous scan) is the base three-kwarg call. The
        # list passed in keeps its internal underscore keys (the orchestrator
        # reads them); every wire body below gets public_vision_products().
        _compare_extra = {}
        if vision_identity_v2_enabled():
            _scan_user_id = user.get("id") if user else None
            if _scan_user_id:
                _compare_extra["user_id"] = _scan_user_id
                _scan_prefs = await _camera_user_preferences(_scan_user_id)
                if _scan_prefs:
                    _compare_extra["user_preferences"] = _scan_prefs
        _t_compare = time.perf_counter()
        result = await service.compare_from_text(
            query, region=region, vision_products=products, nocache=nocache, **_compare_extra,
            **({"fragrance_gate": _gate_decision} if _gate_decision is not None else {}),
            **({"kb_price_asof": True} if _kb_serve.client_price_asof(request) else {}),
        )
        compare_ms = int((time.perf_counter() - _t_compare) * 1000)
        # S81-10: the orchestrator's post-resolve refusal (already counted there) is
        # the review-safe action "error" body with both refunds, BEFORE the
        # unsuccessful-result handling, so ENABLE_CAMERA_FAILURE_ENVELOPE never turns
        # it into comparison_failed (no lifetime bump, no history row, no search log).
        if _gate_decision is not None and result.get("code") == _category_gate.CODE:
            _refund_reserved_credit("usage_refund.image.category_not_live")
            _refund_anon_credit("usage_refund.image.anon.category_not_live")
            return _category_gate.camera_refusal_body(result.get("category"), vision_cost)

        # R-METER (W2-1b): compare_from_text mostly RETURNS its failures
        # (`success: False` + TIMEOUT / INSUFFICIENT_DATA / LLM_UNAVAILABLE /
        # CONTENT_UNAVAILABLE, or the code-less generic except-branch) instead
        # of raising, and this route never read `success` -- it served every
        # one of them as a delivered comparison.
        comparison_unsuccessful = not result.get("success")
        if comparison_unsuccessful and not result.get("code") and "error" in result:
            # UNFLAGGED (M13-26 class): a code-less failure's `error` is the
            # service's str(e) -- measured carrying an OpenAI key tail. Only
            # that one value changes; every other key is untouched.
            result["error"] = CAMERA_UNSUCCESSFUL_CONSTANT_ERROR
        # Under ENABLE_PAID_ROUTE_METERING an unsuccessful result is a
        # NON-delivery: refund, no lifetime bump, no history row, failure log.
        unsuccessful_not_billed = (
            comparison_unsuccessful and paid_route_metering_enabled()
        )

        # Inject vision metadata
        # COST-METER (#66) G5: the vision entries + the compare's own
        # metadata.openai (the compare's ledger only), merged into ONE key.
        # Attached only when something was recorded -- the compare's own
        # summary or at least one vision dispatch (identify_products always
        # dispatches in production; a stubbed identify records nothing and the
        # W2-1 camera body pins stay byte-identical).
        vision_openai = summarize_openai_ledger(vision_ledger)
        compare_openai = (
            result["metadata"].get("openai") if isinstance(result.get("metadata"), dict) else None
        )
        merged_openai = merge_openai_summaries(vision_openai, compare_openai)
        recorded_openai = compare_openai is not None or (vision_openai or {}).get("calls", 0) > 0
        if result.get("metadata"):
            result["metadata"]["input_method"] = "camera"
            result["metadata"]["vision_cost"] = vision_cost
            result["metadata"]["total_cost"] = round(
                result["metadata"].get("total_cost", 0) + vision_cost, 6
            )
            result["metadata"]["identified_products"] = public_vision_products(products)
        else:
            result["metadata"] = {
                "input_method": "camera",
                "vision_cost": vision_cost,
                "identified_products": public_vision_products(products),
            }
        if merged_openai is not None and recorded_openai:
            result["metadata"]["openai"] = merged_openai
        # S81-03 (ENABLE_LLM_LEDGER_V2): the vision call merged into the compare's
        # metadata.llm under the same condition as metadata.openai; a failure keeps
        # the body as built, with ONE WARNING (R-S03-5).
        if _llm_pricing.llm_ledger_v2_enabled():
            try:
                # S81-06 (R-S06-10 / C13): the camera scope's non-OpenAI records
                # (a Claude vision call, an escalation) join the vision summary;
                # None when no role flag is ON, so the base list is unchanged.
                _camera_llm = list(camera_scope.get("llm_records") or []) if camera_scope else []
                vision_llm = _llm_pricing.summarize_llm_records(
                    [_llm_pricing.openai_entry_record(e) for e in vision_ledger] + _camera_llm
                )
                compare_llm = result["metadata"].get("llm")
                merged_llm = _llm_pricing.merge_llm_summaries(vision_llm, compare_llm)
                if merged_llm is not None and (compare_llm is not None or vision_llm["calls"] > 0):
                    result["metadata"]["llm"] = merged_llm
            except Exception as _exc:  # noqa: BLE001 -- telemetry never breaks a delivery
                logger.warning("[LLM-LEDGER] camera failed type=%s -- base value", type(_exc).__name__)
        # B1-TIMINGS (R0-6): flag first; then only into an EXISTING stage_timings_ms dict.
        stamp_camera_stage_timings(
            result, vision_ms=vision_ms, vision_moderation_ms=vision_moderation_ms,
            compare_ms=compare_ms,
        )

        result["action"] = "comparison"

        duration_ms = int((time.time() - start_time) * 1000)
        user_id = user.get("id") if user else None

        if unsuccessful_not_billed:
            # Non-delivery exit 7 (R-METER W2-1b): the comparison ran and
            # returned a failure. The body is still decided by the envelope
            # flag below, so metering ON alone moves the accounting only.
            if not _truth:
                fire_and_forget(
                    log_search(
                        query=query, input_type="camera", user_id=user_id,
                        products_found=product_names, success=False,
                        error_message=result.get("code") or CAMERA_UNSUCCESSFUL_CONSTANT_ERROR,
                        cost=result.get("metadata", {}).get("total_cost", 0),
                        duration_ms=duration_ms, **_syn,
                    ),
                    label="log_search.camera.unsuccessful",
                )
            _refund_reserved_credit("usage_refund.image.comparison_unsuccessful")
            _refund_anon_credit("usage_refund.image.anon.comparison_unsuccessful")
            if _truth:
                # W4-13 T6: the real cost (C9/R3), AFTER the refunds (C3/R2).
                fire_and_forget(
                    log_search(
                        query=query, input_type="camera", user_id=user_id,
                        products_found=product_names, success=False,
                        error_message=result.get("code") or CAMERA_UNSUCCESSFUL_CONSTANT_ERROR,
                        cost=_camera_log_cost(result, vision_cost),
                        duration_ms=duration_ms, **_syn,
                    ),
                    label="log_search.camera.unsuccessful",
                )
            if camera_failure_envelope_enabled():
                return _camera_failure_envelope(
                    result, request, public_vision_products(products), vision_cost
                )
            return result

        # Fire-and-forget: log search + save history — Bundle D 2.B.6 WRAP
        # (search-log fail = lost analytics; save-comparison fail = missing
        # history row for the user).
        fire_and_forget(
            log_search(
                query=query, input_type="camera", user_id=user_id,
                products_found=product_names, success=True,
                cost=(
                    _camera_log_cost(result, vision_cost)
                    if _truth and comparison_unsuccessful
                    else result.get("metadata", {}).get("total_cost", 0)
                ),
                duration_ms=duration_ms,
                **(_partial_log_note(result) if _truth else {}), **_syn,
            ),
            label="log_search.camera.success",
        )
        if user_id:
            fire_and_forget(
                save_comparison_and_track_cohort(
                    full_response=result, query=query,
                    input_type="camera", user_id=user_id,
                ),
                label="save_comparison.camera",
            )
            # W2-1: the DELIVERY exit -- the one path that keeps the credit and
            # must never refund. The daily+monthly credit was reserved
            # atomically at the gate; only the Supabase lifetime counter is
            # left, exactly as `text_compare` does it.
            if usage_consumed:
                fire_and_forget(
                    record_lifetime_comparison(user_id, user.get("access_token", "")),
                    label="record_lifetime.image",
                )

        # M13-03: meter the anonymous device only when a real comparison ran.
        if device_fp:
            fire_and_forget(record_anon_comparison(device_fp), label="record_anon.image")

        if comparison_unsuccessful and camera_failure_envelope_enabled():
            # Metering OFF, envelope ON: the body says what happened; the
            # accounting above is today's (history + success log) by design --
            # the no-bill half belongs to ENABLE_PAID_ROUTE_METERING.
            return _camera_failure_envelope(
                result, request, public_vision_products(products), vision_cost
            )
        # B1 (S80, B1-R6): the status message on the DELIVERY exit only -- an unsuccessful
        # body served here with metering and the envelope both OFF is not a delivery.
        if result.get("success") is True:
            capture_result_status(result, "camera", vision_ms=vision_ms, compare_ms=compare_ms)
            _compare_runs.record_compare_run(result, "camera", vision_ms=vision_ms, compare_ms=compare_ms, extra_records=vision_ledger)
        return result

    except Exception as e:
        logger.error(f"[IMAGE] Comparison failed after identification: {e}", exc_info=True)

        duration_ms = int((time.time() - start_time) * 1000)
        # Bundle D 2.B.6 WRAP: failure-path log is doubly important; silent
        # fail here = no record of why the camera flow crashed.
        if not _truth:
            fire_and_forget(
                log_search(
                    query=query, input_type="camera",
                    user_id=user.get("id") if user else None,
                    products_found=product_names, success=False,
                    error_message=str(e), duration_ms=duration_ms, **_syn,
                ),
                label="log_search.camera.failure",
            )

        # Non-delivery exit 6 of 6.
        _refund_reserved_credit("usage_refund.image.comparison_failed")
        _refund_anon_credit("usage_refund.image.anon.comparison_failed")
        if _truth:
            # W4-13 T7: vision_cost only (the comparison's own spend is
            # unknowable on a raise), AFTER the refunds (C3/R2). Post-green
            # ruling R9(b): R1's floor covers this row -- a constant, never
            # str(e) (flag OFF keeps today's str(e), the leak the flag closes).
            fire_and_forget(
                log_search(
                    query=query, input_type="camera",
                    user_id=user.get("id") if user else None,
                    products_found=product_names, success=False,
                    error_message="camera_exception",
                    cost=round(_log_cost_value(vision_cost) or 0.0, 6),
                    duration_ms=duration_ms, **_syn,
                ),
                label="log_search.camera.failure",
            )

        # M13-26: never surface str(e) to the client — it embeds hostnames, table
        # names, Postgres codes and upstream URLs. Return the unified error
        # envelope (constant message + code + request_id), keeping str(e) only in
        # the log/Sentry path above and the fire-and-forget log_search error. The
        # action + products keys stay so the frontend can still fall back to text
        # compare (mirrors _surface_comparison_failure in text_routes.py).
        return {
            "success": False,
            "action": "comparison_failed",
            "error": "Products identified — comparing them is unavailable right now.",
            "code": "INTERNAL_ERROR",
            "request_id": getattr(request.state, "request_id", "unknown"),
            "products": public_vision_products(products),
            "vision_cost": vision_cost,
            "message": "Products identified but comparison failed. You can compare them via text.",
        }
