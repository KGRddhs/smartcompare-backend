"""
Text Comparison Routes - API endpoints for text-based product comparisons
"""
import asyncio
import json
import logging
import math
import os
import time
from typing import Any, List, Optional, Dict, AsyncGenerator
from fastapi import APIRouter, HTTPException, Path, Query, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, model_validator

from app.services.structured_comparison_service import (
    get_comparison_service,
    get_regional_prices,
    INTERNAL_ERROR_FRIENDLY_MESSAGE,
    PRODUCT_PARSE_FAILURE_MESSAGE,
)
from app.api.auth_routes import get_optional_user
from app.api.admin_routes import verify_admin_key
from app.services.auth_service import get_user_preferences
from app.services.database_service import (
    save_comparison,
    log_search,
    search_log_truth_enabled,
    search_log_synthetic_marker_enabled,
    _is_synthetic_request,
)
from app.services.feedback_service import (
    persist_comparison,
    save_comparison_and_track_cohort,
    track_after_persist,
)
from app.middleware.rate_limiter import limiter
from app.services.usage_service import (
    consume_comparison_credit,
    refund_comparison_credit,
    record_lifetime_comparison,
    anon_usage_gate_enabled,
    valid_device_fingerprint,
    check_anon_usage_allowed,
    record_anon_comparison,
    device_quota_kwargs,  # S81-09: {} with ENABLE_DEVICE_DAILY_QUOTA OFF
    usage_limit_extras,  # S81-09: {} for every base consume result
)
from app.utils.async_utils import fire_and_forget
from app.utils import typed_text
from app.utils.typed_text import typed_text_tag
from app.services.extraction_service import normalize_output_lang
# B1 (S80, ENABLE_RESULT_STATUS_METADATA): one status message per delivery exit.
from app.services.sentry_service import capture_result_status
from app.services import compare_runs as _compare_runs  # S81-22: ENABLE_COMPARE_RUN_LEDGER, read inside per call
# S81-10 FRAGRANCE-ONLY-GATE (ENABLE_FRAGRANCE_ONLY_GATE): the pre-consume gate of the
# three compare routes, reached through the module attribute (a stdlib-only module).
from app.services import category_gate as _category_gate
# S81-18 KB-FIRST-SERVE (ENABLE_KB_FIRST_SERVE): the X-Client-Capabilities reader of the
# four compare call sites (module attribute; flag OFF = one env read, no keyword passed).
from app.services import kb_serve as _kb_serve
# INC-P2 PRICE-NOT-LOST (ENABLE_PRICE_NOT_LOST): the X-Client-Capabilities `price_size`
# reader of the three phone compare call sites (GET, POST, stream; module attribute;
# flag OFF = one env read, no keyword passed).
from app.services import price_service as _price_service
# S81-20 RESULT-GATE (ENABLE_RESULT_GATE): the route-exit gate, reached through the
# module attribute (a stdlib-only module; the flag is read inside, per call).
from app.services import result_gate as _rg
# INC-R1 RESOLVE-OR-ASK (ENABLE_PRODUCT_RESOLVER): the ask refusal's additive keys at the
# 400 builder and the ask exits of the three compare routes (module attribute; the flag
# is read inside, FIRST).
from app.services import product_resolver as _product_resolver

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/text", tags=["text-comparison"])


def preverdict_disconnect_abort_enabled() -> bool:
    """True iff a PRE-verdict SSE disconnect closes the orchestrator generator
    instead of draining it (M18 CD-interactions-01 Half B, default OFF).

    Half A of that finding (refund the gate-reserved credit and skip metering
    when the client left before the final payload) is UNFLAGGED — it is a pure
    accounting correction with no result fork for legitimate completed traffic.
    This flag covers only the RESOURCE half: with it ON the route stops pulling
    from `compare_from_text_streaming` and awaits its `aclose()`, so the
    default-unbounded verdict/critique/moderation OpenAI tail is not paid for a
    comparison nobody will read. Read PER CALL from os.getenv (the
    ``price_service.exact_gate_enabled`` idiom) so Railway flips it without a
    restart, and so flag OFF is byte-identical to the M13-35 drain.
    """
    return os.getenv("ENABLE_PREVERDICT_DISCONNECT_ABORT", "").strip().lower() in (
        "true", "1", "yes", "on",
    )


def comparison_id_echo_enabled() -> bool:
    """True iff the text compare routes AWAIT the comparisons insert and echo
    its id (W3-2 / MB-NETWORK-CONTRACT-07, `ENABLE_COMPARISON_ID_ECHO`,
    default OFF).

    Flag OFF is today's exact pre-W3-2 path on all three routes: POST and GET
    hand `save_comparison_and_track_cohort(...)` to `fire_and_forget` under
    today's label and the response gains no `comparison_id` key; the stream's
    hoisted insert block never runs, so its `finally` fires the same composite
    under the M18 CD-interactions-01 gate, which this unit leaves byte-unchanged.

    Flag ON moves ONE Supabase round trip onto the user-facing critical path so
    the response can name the row it just wrote. That is why it is flagged: with
    `ENABLE_SUPABASE_CLIENT_REUSE` OFF (prod today, both services) the admin
    client is a bare `create_client` with no `ClientOptions`, so the postgrest
    ceiling is the library's 120 s default rather than the ~285 ms a healthy
    insert costs — an unflagged version had no kill switch for that tail.
    See `comparison_id_persist_timeout_seconds` for the bound, and the PR body
    for the activation preconditions.

    Read PER CALL from `os.getenv` (the ``price_service.exact_gate_enabled``
    idiom) so Railway flips it without a restart; never cached at import.
    """
    return os.getenv("ENABLE_COMPARISON_ID_ECHO", "").strip().lower() in (
        "true", "1", "yes", "on",
    )


_COMPARISON_ID_PERSIST_TIMEOUT_DEFAULT = 5.0


def comparison_id_persist_timeout_seconds() -> float:
    """Wall-clock bound on the awaited insert (`COMPARISON_ID_PERSIST_TIMEOUT_SECONDS`,
    default 5.0), read PER CALL.

    An unparseable, non-positive or non-finite value falls back to the default:
    `float()` accepts ``inf`` and ``nan``, and ``inf`` would silently reinstate
    the unbounded wait this knob exists to close (``nan`` fails every comparison
    and would disable the echo path outright). This knob has no "unbounded"
    setting.

    HONEST LIMIT — this bound is EFFECTIVE only when `run_db` yields, i.e.
    `ENABLE_SYNC_DB_OFFLOAD` ON. With that flag OFF `run_db` executes the
    blocking `.execute()` INLINE in the coroutine, so the event loop is blocked
    and no timeout can fire until the call returns; the real ceiling in that
    configuration is W0-2's transport timeout
    (`SUPABASE_POSTGREST_TIMEOUT_SECONDS`, itself gated on
    `ENABLE_SUPABASE_CLIENT_REUSE`), and absent that, supabase-py's 120 s
    default.
    """
    raw = os.getenv("COMPARISON_ID_PERSIST_TIMEOUT_SECONDS", "").strip()
    if not raw:
        return _COMPARISON_ID_PERSIST_TIMEOUT_DEFAULT
    try:
        value = float(raw)
    except ValueError:
        logger.warning(
            "COMPARISON_ID_PERSIST_TIMEOUT_SECONDS=%r is not a number; "
            "using the %.1fs default", raw, _COMPARISON_ID_PERSIST_TIMEOUT_DEFAULT,
        )
        return _COMPARISON_ID_PERSIST_TIMEOUT_DEFAULT
    if value <= 0 or not math.isfinite(value):
        logger.warning(
            "COMPARISON_ID_PERSIST_TIMEOUT_SECONDS=%r is not a positive finite number; "
            "using the %.1fs default", raw, _COMPARISON_ID_PERSIST_TIMEOUT_DEFAULT,
        )
        return _COMPARISON_ID_PERSIST_TIMEOUT_DEFAULT
    return value


async def _persist_comparison_bounded(
    *,
    full_response: Dict,
    query: str,
    input_type: str,
    user_id: str,
) -> Optional[str]:
    """`persist_comparison` under `asyncio.wait_for`. THE single awaited-insert
    site for all three text routes, so the bound cannot be added to two of them
    and forgotten on the third.

    A timeout is treated exactly like a failed insert: WARNING + None, so the
    route echoes an honest `comparison_id: null` and `track_after_persist`'s
    falsy gate skips every follow-up. `persist_comparison` swallows `Exception`
    but not `BaseException`, so `wait_for`'s cancellation propagates cleanly.
    On 3.11+ `asyncio.TimeoutError` IS the builtin `TimeoutError`.
    """
    timeout = comparison_id_persist_timeout_seconds()
    try:
        return await asyncio.wait_for(
            persist_comparison(
                full_response=full_response, query=query,
                input_type=input_type, user_id=user_id,
            ),
            timeout=timeout,
        )
    except asyncio.TimeoutError:
        logger.warning(
            "persist_comparison exceeded COMPARISON_ID_PERSIST_TIMEOUT_SECONDS "
            "(%.3fs, input_type=%s); echoing comparison_id: null. The row may "
            "still land server-side — the client just cannot name it.",
            timeout, input_type,
        )
        return None


def paid_route_metering_enabled() -> bool:
    """True iff the two unmetered paid doors are gated and `/text/prices` is
    admin-only (W2-1, `ENABLE_PAID_ROUTE_METERING`, default OFF).

    THE SINGLE DEFINITION for the whole unit -- `app.api.image_routes` and
    `app.api.url_routes` import this one rather than re-parsing the env, so a
    second reader can never drift from it (the lesson #136 recorded when
    `product_data_service` grew its own copy of a `price_service` gate).

    Flag ON:
      * `POST /api/v1/image/identify` and `POST|GET /api/v1/url/compare`
        consume a freemium credit at the gate for an AUTHENTICATED caller
        (429 `USAGE_LIMIT` on refusal) and refund it on every non-delivery
        exit, mirroring `text_compare` -- today both run a paid Vision /
        extraction + verdict pass with no tier check at all.
      * A delivered `/url/compare` writes its history row
        (`save_comparison_and_track_cohort(input_type="url")`), so a URL
        comparison finally appears in the History tab.
      * `GET /api/v1/text/prices/{product}` requires `X-Admin-Key` (the
        treatment its already-admin-gated sibling `GET /text/price-kpi` got in
        M13-03; it has zero client callers) and its rate-limit bucket stops
        varying with the path parameter.

    Flag OFF: every one of those is a no-op. The category chip + the
    `generate_comparison` / `parse_product_query` tuple unpacks that ship in the
    same change are DELIBERATELY unflagged -- they are pure defect fixes
    (M13-10 / M13-44 class) and a flag would leave the routes broken with it off.

    Read PER CALL from `os.getenv` (the `price_service.exact_gate_enabled`
    idiom) so Railway flips it without a restart; never cached at import.
    """
    return os.getenv("ENABLE_PAID_ROUTE_METERING", "").strip().lower() in (
        "true", "1", "yes", "on",
    )


def _paid_route_metering_disabled() -> bool:
    """`exempt_when` inverse of the flag, for the flag-OFF limiter branch."""
    return not paid_route_metering_enabled()


# ============================================
# U13: the paid routes require a caller (ENABLE_COMPARE_AUTH_REQUIRED)
# ============================================
# Spec: docs/investigations/2026-10-03-session-71-state/U13_COMPARE_AUTH_SPEC.md.
# The two guards below are attached with the ROUTER decorator's
# `dependencies=[Depends(...)]` (D1), so they run before the usage gate, the
# preferences fetch, the anon-fingerprint gate, the DNS/SSRF resolve,
# `log_search`, every provider leg, schema/query validation (422) and the
# slowapi check (an anonymous refusal never consumes the shared bucket). Only
# JSON decoding and multipart parsing precede them (fastapi 0.141.1, L5).
# Handler signatures and bodies are unchanged. `url_routes` and `image_routes`
# import these definitions; nothing re-parses the env (R7).

_PAID_AUTH_DETAIL = {"code": "AUTH_REQUIRED", "error": "Sign in to continue."}

# D7 refusal reasons. Logged as constants; never a header, token or path value.
_PAID_AUTH_NO_CREDENTIAL = "NO_CREDENTIAL"
_PAID_AUTH_BEARER_REJECTED = "BEARER_REJECTED"
_PAID_AUTH_ADMIN_KEY_INVALID = "ADMIN_KEY_INVALID"
_PAID_AUTH_ADMIN_REQUIRED = "ADMIN_REQUIRED"


def compare_auth_required_enabled() -> bool:
    """True iff the ten paid routes refuse an anonymous caller (U13,
    `ENABLE_COMPARE_AUTH_REQUIRED`, default OFF).

    Flag ON: the six app routes (POST/GET `/text/compare`, GET
    `/text/compare/stream`, POST/GET `/url/compare`, POST `/image/identify`)
    need a signed-in user or the admin credential (`X-Admin-Key`); the four
    routes with no app caller (POST `/text/quick`, GET `/text/prices/{product}`,
    POST/GET `/url/extract`) need the admin credential. Anything else is a 401
    `AUTH_REQUIRED` (a wrong admin key a 403 `FORBIDDEN`) before any work.

    Flag OFF: both guards return at once -- no header read, no log, no call.

    Read PER CALL from `os.getenv` (the `price_service.exact_gate_enabled`
    idiom) so Railway flips it without a restart; never cached at import.
    """
    return os.getenv("ENABLE_COMPARE_AUTH_REQUIRED", "").strip().lower() in (
        "1", "true", "yes", "on",
    )


def _paid_route_label(request: Request) -> str:
    """`<METHOD> <route template>` for the D7 log line -- the TEMPLATE from
    `scope["route"]` (e.g. `/api/v1/text/prices/{product}`), never the
    concrete path, which can carry the caller's product string."""
    route = request.scope.get("route")
    template = getattr(route, "path", None)
    if not isinstance(template, str) or not template:
        template = "?"
    return f"{request.method} {template}"


def _refuse_paid_route(request: Request, reason: str):
    """Log the one D7 refusal line and raise the 401 `AUTH_REQUIRED` envelope."""
    logger.info(
        "[paid-auth] refused route=%s reason=%s",
        _paid_route_label(request), reason,
    )
    raise HTTPException(status_code=401, detail=dict(_PAID_AUTH_DETAIL))


def _admin_credential_passes(request: Request) -> bool:
    """The admin credential (D3): True on a valid `X-Admin-Key`, False when the
    header is ABSENT or EMPTY ("no admin attempt" -- the emptiness guard runs
    before any compare, as `compare_digest(b"", b"")` is True), and the
    existing 403 `FORBIDDEN` "Invalid admin key" when a non-empty header fails
    (or `ADMIN_API_KEY` is unset). `verify_admin_key` is reused verbatim
    (bytes, surrogateescape, `hmac.compare_digest`). The value is read off
    `request.headers`, never a declared `Header(...)` parameter, so the
    OpenAPI surface does not change (spec 2.4). Never logged, never echoed."""
    supplied = request.headers.get("x-admin-key", "")
    if not supplied:
        return False
    try:
        verify_admin_key(supplied)
    except HTTPException:
        logger.info(
            "[paid-auth] refused route=%s reason=%s",
            _paid_route_label(request), _PAID_AUTH_ADMIN_KEY_INVALID,
        )
        raise
    logger.info(
        "[paid-auth] admin credential accepted route=%s",
        _paid_route_label(request),
    )
    return True


async def require_paid_route_user(
    request: Request, user: Optional[Dict] = Depends(get_optional_user)
) -> Optional[Dict]:
    """U13 guard for the six app routes (D2). `user` comes from the same
    `Depends(get_optional_user)` the handlers declare, so the dependency cache
    keeps it to ONE `verify_token` per request and the OpenAPI parameters do
    not change.

    Flag ON: a resolved user passes (the admin header is not consulted); else
    a valid admin credential passes (the route then runs as today's anonymous
    caller: no usage consumption, no history row); else 401 `AUTH_REQUIRED`.
    A rejected bearer never downgrades silently (D5): strict OFF it arrives
    here as None and is refused (`BEARER_REJECTED`); strict ON
    `get_optional_user` has already raised its own 401."""
    if not compare_auth_required_enabled():
        return user
    if user:
        return user
    if _admin_credential_passes(request):
        # S81-10 (R-S10-8, GC-6): the admin-key harness path is marked so the
        # fragrance gate bypasses it; set ONLY here (no log, no body change).
        request.state.paid_route_admin = True
        return None
    if request.headers.get("authorization"):
        _refuse_paid_route(request, _PAID_AUTH_BEARER_REJECTED)
    _refuse_paid_route(request, _PAID_AUTH_NO_CREDENTIAL)


async def require_paid_route_admin(request: Request) -> None:
    """U13 guard for the four paid routes with no app caller (D2, UR3): only
    the admin credential passes. It never resolves a bearer (no Supabase
    call); a bearer-only caller is refused (`ADMIN_REQUIRED`), an empty or
    absent `X-Admin-Key` is 401, a wrong one 403. Flag OFF: returns at once."""
    if not compare_auth_required_enabled():
        return None
    if _admin_credential_passes(request):
        return None
    if request.headers.get("authorization"):
        _refuse_paid_route(request, _PAID_AUTH_ADMIN_REQUIRED)
    _refuse_paid_route(request, _PAID_AUTH_NO_CREDENTIAL)


# ============================================
# Request/Response Models
# ============================================

def _note_typed(query: Optional[str], product_a: Optional[str], product_b: Optional[str]) -> None:
    """LOG-RED-2: the typed texts go into this request's box, from which the log formatter
    knows them, and the comparison's one key line is written, before any fetch."""
    typed_text.note("q", query)
    typed_text.note("a", (product_a or "").strip())
    typed_text.note("b", (product_b or "").strip())
    logger.info("[COMPARE_KEY] %s", typed_text.compare_key())


class TextCompareRequest(BaseModel):
    """Request for text-based comparison.

    Accepts two shapes (dual-shape Pydantic pattern, spec § 5.1):
      - Legacy: {"query": "iPhone 15 vs Galaxy S24"}
      - New:    {"product_a": "iPhone 15", "product_b": "Galaxy S24"}

    Sending both or neither raises 422. When product_a + product_b are
    provided, they are concatenated into `query` so the rest of the
    handler is shape-agnostic; the explicit pair is also surfaced via
    a separate kwarg to skip parse_product_query() downstream.
    """
    # M13-25: mirror the GET twin's length caps so the POST body cannot be used
    # as an unauthenticated log-flood / search_logs row-bloat primitive (FastAPI
    # applies no default body-size limit). q=500, product_a/b=80 match GET;
    # region + selected_category are bounded to their real value ranges.
    query: Optional[str] = Field(default=None, max_length=500)
    product_a: Optional[str] = Field(default=None, max_length=80)
    product_b: Optional[str] = Field(default=None, max_length=80)
    region: str = Field(default="bahrain", max_length=20)
    include_specs: bool = True
    include_reviews: bool = True
    include_pros_cons: bool = True
    selected_category: Optional[str] = Field(default=None, max_length=40)
    lang: Optional[str] = Field(default=None, max_length=8)

    @model_validator(mode="after")
    def normalize_shape(self) -> "TextCompareRequest":
        has_pair = bool(self.product_a and self.product_a.strip()
                        and self.product_b and self.product_b.strip())
        has_query = bool(self.query and self.query.strip())
        if has_pair and has_query:
            raise ValueError("Send EITHER query OR product_a+product_b, not both")
        if not has_pair and not has_query:
            raise ValueError("Send product_a+product_b OR query")
        if has_pair:
            self.query = f"{self.product_a.strip()} vs {self.product_b.strip()}"
        return self


class QuickCompareRequest(BaseModel):
    """Quick comparison with just product names"""
    product1: str
    product2: str
    region: str = "bahrain"


_DEFAULT_FAILURE_MESSAGE = "Comparison failed"

# W4-9 (PO-RECORDED-MEASURED-05) — the ONLY strings the orchestrators emit on
# the codeless failure arm (the parser exits, plus this module's own `.get`
# default). Anything ELSE arriving without a `code` did not come from a
# reviewed exit and is treated as a leaked exception: redacted to the unified
# INTERNAL_ERROR envelope. An allowlist, not a heuristic — a substring check on
# "relation" or "Traceback" would pass the next unfamiliar message through.
# Used by BOTH floors: the sync `_surface_comparison_failure` and the SSE
# `error`-event floor in `text_compare_stream`.
_CODELESS_SAFE_MESSAGES = frozenset({
    _DEFAULT_FAILURE_MESSAGE,
    PRODUCT_PARSE_FAILURE_MESSAGE,
})


def _is_codeless_safe_message(msg) -> bool:
    # The isinstance check keeps both floors failing CLOSED: a non-str `error`
    # (list/dict) is unhashable, and a bare frozenset membership test would
    # raise TypeError at the last gate before the wire instead of redacting.
    return isinstance(msg, str) and msg in _CODELESS_SAFE_MESSAGES


# W4-13 (ENABLE_SEARCH_LOG_TRUTH, flag 1) -- search_logs row builders. Each is
# TOTAL over any input (ruling C3: a raising builder must never be able to
# skip a refund) and none is reached with the flag OFF except the flag-2
# splat below, which is {} when flag 2 is OFF.
def _log_cost_value(v) -> Optional[float]:
    """A finite, non-negative int/float (never bool) as a float, else None.
    An int too large for a float (float(10**400) raises OverflowError) is
    None too: this builder runs after the refund and before the route's own
    raise, so it may never replace that exception (C3 totality)."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    try:
        v = float(v)
    except OverflowError:
        return None
    if not math.isfinite(v) or v < 0:
        return None
    return v


def _failure_log_cost(obj) -> float:
    """T1: the TOP-LEVEL `total_cost` every orchestrator failure dict carries,
    else `metadata.total_cost`, else 0.0 (non-dict, NaN, inf, negative, bool,
    str -> 0.0)."""
    if not isinstance(obj, dict):
        return 0.0
    top = _log_cost_value(obj.get("total_cost"))
    if top is not None:
        return top
    md = obj.get("metadata")
    m = _log_cost_value(md.get("total_cost")) if isinstance(md, dict) else None
    return m if m is not None else 0.0


def _failure_log_message(obj) -> Optional[str]:
    """Ruling R1: a failure row's `error_message` passes the SAME W4-9 codeless
    floor the response does (`_is_codeless_safe_message` -- no second
    allowlist). A CODED result logs its message unchanged; a CODELESS one whose
    message is not a reviewed sentence logs INTERNAL_ERROR_FRIENDLY_MESSAGE,
    so an exception's str(e) never lands in search_logs. Non-dict -> None."""
    if not isinstance(obj, dict):
        return None
    if obj.get("code"):
        return obj.get("error")
    msg = obj.get("error", _DEFAULT_FAILURE_MESSAGE)
    return msg if _is_codeless_safe_message(msg) else INTERNAL_ERROR_FRIENDLY_MESSAGE


def _partial_log_note(result) -> Dict[str, str]:
    """T2 (ruling Q4): {'error_message': 'partial:<stage>'} for a delivered
    partial -- `success` stays True (it WAS delivered, metered and saved)."""
    md = result.get("metadata") if isinstance(result, dict) else None
    if isinstance(md, dict) and md.get("partial") is True:
        return {"error_message": "partial:" + str(md.get("partial_stage") or "unknown")}
    return {}


def _log_products_found(result) -> List[str]:
    """T8/T9 delivery rows: `brand name` per product dict; [] when `products`
    is not a list (ruling R7: a NEW row builder may never turn a delivered
    200 into a 500)."""
    items = result.get("products") if isinstance(result, dict) else None
    if not isinstance(items, list):
        return []
    return [
        f"{p.get('brand', '')} {p.get('name', '')}".strip()
        for p in items if isinstance(p, dict)
    ]


def _success_log_cost(result):
    """T9 delivery row: `metadata.total_cost` as the other success rows read
    it, else 0 -- total when `metadata` is absent, None or not a dict."""
    md = result.get("metadata") if isinstance(result, dict) else None
    return md.get("total_cost", 0) if isinstance(md, dict) else 0


def _search_log_synthetic_kwargs(request) -> Dict[str, bool]:
    """Flag 2 (ENABLE_SEARCH_LOG_SYNTHETIC_MARKER): {} OFF, so no new kwarg
    reaches `log_search`; ON, the caller's explicit True/False."""
    if not search_log_synthetic_marker_enabled():
        return {}
    return {"is_synthetic": _is_synthetic_request(request)}


# WS1 (genuine-bh-latency bundle, D2) — map a non-success comparison result to
# the right wire surface. Replaces the old blanket `HTTPException(400)` that
# collapsed EVERY failure code (including TIMEOUT) into BAD_REQUEST.
#
# Contract (error_handler.py unwraps a structured detail dict, preserving the
# code even on a 503 — verified against http_exception_handler):
#   - CONTENT_UNAVAILABLE → return the structured dict as-is at HTTP 200
#     (Bundle B content-safety surface; FE reads the body, not the status).
#   - TIMEOUT             → HTTPException(503, {code:"TIMEOUT", error}) → the
#     unified envelope surfaces code:"TIMEOUT" (transient/retryable), NOT 400.
#   - everything else (INSUFFICIENT_DATA, parser-failure, generic) → HTTP 400.
#
# Returns a dict to early-return (CONTENT_UNAVAILABLE) or raises HTTPException.
def _surface_comparison_failure(result: Dict):
    code = result.get("code")
    error_msg = result.get("error", _DEFAULT_FAILURE_MESSAGE)
    if code == "CONTENT_UNAVAILABLE":
        # Preserve the structured body (FE matches the spec contract). Wrapping
        # in HTTPException would drop the layer/extra keys via str(detail).
        return result
    if code in ("TIMEOUT", "LLM_UNAVAILABLE"):
        # D2 — transient timeout. Structured detail so the envelope keeps
        # code:"TIMEOUT" (error_handler overrides the 503→FEATURE_DISABLED
        # default when a code is supplied). 503, NOT 400.
        #
        # W1-3 (adversarial review MAJOR 4): LLM_UNAVAILABLE joins it. Without
        # this it fell through to the generic arm below and a SERVER-side LLM
        # outage was reported to the client as a 400 client error. It belongs
        # with the other upstream-unavailable surfaces. NOTE: the mobile client
        # has no i18n key for this code yet, so it renders the raw `error`
        # string — which is why that copy is written to the no-scary-copy
        # contract.
        raise HTTPException(
            status_code=503,
            detail={"code": code, "error": error_msg},
        )
    # INSUFFICIENT_DATA + parser-failure + anything unrecognized → 400. Keep
    # the structured code where present so the FE can branch (e.g. show the
    # "choose different products" copy for INSUFFICIENT_DATA).
    if code == _category_gate.CODE:
        # S81-10: the post-resolve refusal keeps its additive category keys (a code
        # only the fragrance gate produces; the error handler passes them under the
        # flag). The url_routes failure arm reaches it too (S81-10b: compare_from_urls
        # returns it for a refused link pair).
        raise HTTPException(status_code=400, detail=_category_gate.http_detail(result))
    if code:
        detail = {"code": code, "error": error_msg}
        # S81-20 (flag read FIRST): an INSUFFICIENT_DATA gate refusal keeps its additive
        # reason (one of four); OFF the detail is the base two keys.
        if (_rg.result_gate_enabled() and code == _rg.GATE_CODE
                and result.get("reason") in _rg.GATE_REASONS):
            detail["reason"] = result["reason"]
        # INC-R1 (flag read FIRST inside): the resolver's ask refusal keeps its additive
        # reason and validated candidates; OFF, and every other result, adds nothing.
        for _key, _value in _product_resolver.http_detail_extras(code, result).items():
            detail.setdefault(_key, _value)
        raise HTTPException(
            status_code=400,
            detail=detail,
        )
    if not _is_codeless_safe_message(error_msg):
        # W4-9 floor. Deliberately does NOT interpolate error_msg — that would
        # re-create the disclosure in a lower-trust log sink; the exception is
        # already logged with exc_info at its source catch. Status stays 400
        # in this unit (ruling R4; 400 -> 500 is follow-up 05d).
        logger.error(
            "[W4-9] codeless comparison failure with an unrecognized message; "
            "redacting to the INTERNAL_ERROR envelope"
        )
        raise HTTPException(
            status_code=400,
            detail={
                "code": "INTERNAL_ERROR",
                "error": INTERNAL_ERROR_FRIENDLY_MESSAGE,
            },
        )
    raise HTTPException(status_code=400, detail=error_msg)


async def _result_gate_budget(request, user):
    """S81-20 (R-S20-38, GC-6): the S81-10 refusal budget at a result-gate refusal.

    Returns (gated, subject, spent). gated is False when ENABLE_FRAGRANCE_ONLY_GATE is
    OFF or on the admin-key path: the refusal is then refunded and never counted (no
    budget read). spent True (the budget is already spent at the refusal) keeps the
    consumed credit and skips the record: the counter has no reader past its cap."""
    if not (_category_gate.fragrance_only_gate_enabled()
            and not getattr(getattr(request, "state", None), "paid_route_admin", False)):
        return False, None, False
    subject = _category_gate.budget_subject(user)
    spent = (await _category_gate.budget_state_async(subject)) is not None
    return True, subject, spent


async def _result_gate_exit(refusal, *, request, user, query, input_type, usage_consumed,
                            consumed_keys, duration_ms, syn, where):
    """S81-20 (ENABLE_RESULT_GATE): the abstain exit of text POST / GET (R-A3). Read the
    refusal budget; when it is not spent, refund FIRST with the consume's keys (the M13-37
    lesson) and count the refusal once; then ONE failure row in both W4-13 states, ONE
    INFO line, and the 400 through the shared mapping, which raises. Never a save, never
    a lifetime bump, never a KB write."""
    user_id = user.get("id") if user else None
    gated, subject, spent = await _result_gate_budget(request, user)
    if not spent:
        if usage_consumed and user_id:
            fire_and_forget(refund_comparison_credit(user_id, consumed_keys),
                            label=f"usage_refund.{where}.result_gate")
        if gated:
            await _category_gate.record_refusal_async(subject)
    fire_and_forget(
        log_search(query=query, input_type=input_type, user_id=user_id, success=False,
                   error_message=_rg.gate_log_message(refusal.get("reason")),
                   cost=_failure_log_cost(refusal), duration_ms=duration_ms, **syn),
        label=f"log_search.{where}.result_gate",
    )
    logger.info("[RESULT_GATE] refused input=%s reason=%s", input_type, refusal.get("reason"))
    _surface_comparison_failure(refusal)


async def _s20_stream_settle(refusal, *, request, user, query, usage_consumed,
                             consumed_keys, duration_ms, syn):
    """S81-20 (GC-7): the stream refusal's settlement, ONE coroutine scheduled from the
    event generator's finally (which itself awaits nothing): read the refusal budget ->
    decide -> refund with the consume's keys or keep the credit (spent) -> count the
    refusal once -> the ONE failure row. Never a save, never a lifetime bump."""
    user_id = user.get("id") if user else None
    try:
        gated, subject, spent = await _result_gate_budget(request, user)
    except Exception as exc:  # noqa: BLE001 -- a failed read refunds, never counts
        logger.warning("[RESULT_GATE] budget read failed: %s", type(exc).__name__)
        gated, subject, spent = False, None, False
    if not spent:
        if usage_consumed and user_id:
            try:
                await refund_comparison_credit(user_id, consumed_keys)
            except Exception as exc:  # noqa: BLE001 -- the row below still lands
                logger.warning("[RESULT_GATE] stream refund failed: %s", type(exc).__name__)
        if gated:
            try:
                await _category_gate.record_refusal_async(subject)
            except Exception as exc:  # noqa: BLE001
                logger.warning("[RESULT_GATE] refusal record failed: %s", type(exc).__name__)
    await log_search(query=query, input_type="text_stream", user_id=user_id, success=False,
                     error_message=_rg.gate_log_message(refusal.get("reason")),
                     cost=_failure_log_cost(refusal), duration_ms=duration_ms, **syn)


async def _resolver_ask_exit(refusal, *, request, user, query, input_type, usage_consumed,
                             consumed_keys, duration_ms, syn, where):
    """INC-R1 RESOLVE-OR-ASK (R1-R9 / R1-R10 / GC-5 Q6): the ask exit of text POST / GET,
    the twin of _result_gate_exit. Read the S81-10 refusal budget; when it is not spent,
    refund FIRST with the consume's keys and count the refusal once (the gate ON only);
    then ONE failure row in both W4-13 states (its error_message the ask sentence) and
    the 400 through the shared mapping, which raises. Never a save, never a lifetime
    bump, never a KB write."""
    user_id = user.get("id") if user else None
    gated, subject, spent = await _result_gate_budget(request, user)
    if not spent:
        if usage_consumed and user_id:
            fire_and_forget(refund_comparison_credit(user_id, consumed_keys),
                            label=f"usage_refund.{where}.resolver:placeholder_identity")
        if gated:
            await _category_gate.record_refusal_async(subject)
    fire_and_forget(
        log_search(query=query, input_type=input_type, user_id=user_id, success=False,
                   error_message=_product_resolver.ASK_MESSAGE,
                   cost=_failure_log_cost(refusal), duration_ms=duration_ms, **syn),
        label=f"log_search.{where}.resolver",
    )
    _surface_comparison_failure(refusal)


async def _resolver_stream_settle(refusal, *, request, user, query, usage_consumed,
                                  consumed_keys, duration_ms, syn):
    """INC-R1 (R1-R9 / R1-R10): the stream ask's settlement, the twin of
    _s20_stream_settle: ONE coroutine scheduled from the event generator's finally (budget
    read -> refund with the consume's keys, or keep the credit when spent -> count once ->
    the ONE failure row). Never a save, never a lifetime bump."""
    user_id = user.get("id") if user else None
    try:
        gated, subject, spent = await _result_gate_budget(request, user)
    except Exception as exc:  # noqa: BLE001 -- a failed read refunds, never counts
        logger.warning("[RESOLVE] ask budget read failed: %s", type(exc).__name__)
        gated, subject, spent = False, None, False
    if not spent:
        if usage_consumed and user_id:
            try:
                await refund_comparison_credit(user_id, consumed_keys)
            except Exception as exc:  # noqa: BLE001 -- the row below still lands
                logger.warning("[RESOLVE] ask stream refund failed: %s", type(exc).__name__)
        if gated:
            try:
                await _category_gate.record_refusal_async(subject)
            except Exception as exc:  # noqa: BLE001
                logger.warning("[RESOLVE] ask refusal record failed: %s", type(exc).__name__)
    await log_search(query=query, input_type="text_stream", user_id=user_id, success=False,
                     error_message=_product_resolver.ASK_MESSAGE,
                     cost=_failure_log_cost(refusal), duration_ms=duration_ms, **syn)


# ============================================
# Endpoints
# ============================================


@router.post("/compare", dependencies=[Depends(require_paid_route_user)])
@limiter.limit("10/minute")
async def text_compare(request: Request, body: TextCompareRequest, user: Optional[Dict] = Depends(get_optional_user)):
    """
    Compare products from natural language query.

    Examples:
    - "iPhone 15 vs Galaxy S24"
    - "compare Nido milk with Almarai"
    - "MacBook Air M3 vs Dell XPS 13"

    Returns structured comparison with:
    - Product specs
    - Regional prices (GCC)
    - Reviews summary
    - Pros/cons
    - Winner recommendation
    """
    _note_typed(body.query, body.product_a, body.product_b)  # LOG-RED-2
    logger.info("Text comparison request: %s", typed_text_tag(body.query))

    service = get_comparison_service()
    start_time = time.time()
    # S81-10 (ENABLE_FRAGRANCE_ONLY_GATE, read first): rule 1 and the refusal budget
    # BEFORE the preferences read and the consume; the admin-key path is never gated.
    _gate = None
    if (_category_gate.fragrance_only_gate_enabled()
            and not getattr(request.state, "paid_route_admin", False)):
        _gate = await _category_gate.text_gate([body.query], user, route="text.post")

    # Fetch user preferences if authenticated
    user_prefs = None
    if user:
        prefs_result = await get_user_preferences(user["id"])
        if prefs_result.get("success") and prefs_result.get("preferences_completed"):
            user_prefs = prefs_result.get("preferences")

    if user and not user_prefs:
        logger.warning(
            f"[PREFS] Authenticated user {user.get('id', 'unknown')} has no preferences. "
            f"prefs_result: {prefs_result}"
        )

    # Usage gate for authenticated users. M13-37: consume the daily/monthly credit
    # ATOMICALLY at the gate (was a TOCTOU — read here, increment fire-and-forget
    # after, so N parallel requests all read the same value and all passed).
    usage_consumed = False
    usage_consumed_keys = None  # S81-20: the consume's keys, exactly as returned
    if user and user.get("id"):
        usage_check = await consume_comparison_credit(
            user["id"], user.get("access_token", ""), **device_quota_kwargs()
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
                }
            )
        usage_consumed = usage_check.get("consumed", False)
        usage_consumed_keys = usage_check.get("consumed_keys")

    # Dual-shape: explicit pair bypasses parse_product_query() in the service
    # (wired via explicit_pair= kwarg in Phase 2). Stored here for forward use.
    explicit_pair = None
    if body.product_a and body.product_b:
        explicit_pair = (body.product_a.strip(), body.product_b.strip())

    result = await service.compare_from_text(
        query=body.query,
        region=body.region,
        include_specs=body.include_specs,
        include_reviews=body.include_reviews,
        include_pros_cons=body.include_pros_cons,
        selected_category=body.selected_category,
        user_preferences=user_prefs,
        user_id=user.get("id") if user else None,
        explicit_pair=explicit_pair,
        **({"output_lang": _ol} if (_ol := normalize_output_lang(body.lang)) else {}),
        **({"fragrance_gate": _gate} if _gate is not None else {}),
        **({"kb_price_asof": True} if _kb_serve.client_price_asof(request) else {}),
        **({"price_size_cap": True} if _price_service.client_price_size(request) else {}),
    )

    duration_ms = int((time.time() - start_time) * 1000)

    _truth = search_log_truth_enabled()
    _syn = _search_log_synthetic_kwargs(request)
    # INC-R1 (flag read FIRST inside): the resolver's ask leaves through its own exit (one
    # refund with the consume's keys, the S81-10 refusal budget, ONE failure row), which raises.
    if _product_resolver.is_ask_refusal(result):
        await _resolver_ask_exit(result, request=request, user=user, query=body.query,
                                 input_type="text", usage_consumed=usage_consumed,
                                 consumed_keys=usage_consumed_keys, duration_ms=duration_ms,
                                 syn=_syn, where="text.post")
    if not result.get("success"):
        # Log failed search — Bundle D 2.B.6 WRAP: failure-path log; silent
        # fail = no record of why a comparison crashed.
        if not _truth:
            fire_and_forget(
                log_search(
                    query=body.query, input_type="text",
                    user_id=user.get("id") if user else None,
                    success=False, error_message=result.get("error"),
                    duration_ms=duration_ms, **_syn,
                ),
                label="log_search.text.post.failure",
            )
        # M13-37: the work failed after the gate reserved a credit — refund it
        # for EVERY failure surface so a failed comparison never burns the user's
        # daily allowance (parity with the legacy record-only-on-success flow).
        # This MUST fire BEFORE _surface_comparison_failure: that call RAISES
        # HTTPException for TIMEOUT/INSUFFICIENT_DATA/generic codes (only
        # CONTENT_UNAVAILABLE returns a dict), so a refund placed after it is
        # unreachable on exactly the common cold-path failures.
        if usage_consumed and user and user.get("id"):
            fire_and_forget(
                refund_comparison_credit(user["id"]),
                label="usage_refund.text.post",
            )
        if _truth:
            # W4-13 T1 + R1: cost + floored message, AFTER the refund (C3/R2).
            fire_and_forget(
                log_search(
                    query=body.query, input_type="text",
                    user_id=user.get("id") if user else None,
                    success=False, error_message=_failure_log_message(result),
                    cost=_failure_log_cost(result),
                    duration_ms=duration_ms, **_syn,
                ),
                label="log_search.text.post.failure",
            )
        # WS1 (D2) — map the failure code to its proper wire surface
        # (CONTENT_UNAVAILABLE→200 body, TIMEOUT→503, else→400). Replaces the
        # old blanket 400 that hid TIMEOUT behind BAD_REQUEST. A best-available
        # PARTIAL has success:true so it never reaches this branch.
        surfaced = _surface_comparison_failure(result)
        if surfaced is not None:
            return surfaced

    # S81-20: the flag is read inside, FIRST; None OFF or on a supported body.
    _refusal = _rg.result_gate_refusal(result)
    if _refusal is not None:
        await _result_gate_exit(_refusal, request=request, user=user, query=body.query,
                                input_type="text", usage_consumed=usage_consumed,
                                consumed_keys=usage_consumed_keys, duration_ms=duration_ms,
                                syn=_syn, where="text.post")

    # Extract product names for logging
    product_names = [f"{p.get('brand', '')} {p.get('name', '')}".strip()
                     for p in result.get("products", [])]

    user_id = user.get("id") if user else None

    # Fire-and-forget: log search + save history — Bundle D 2.B.6 WRAP
    # (log_search fail = lost analytics; save_comparison fail = missing
    # history row; record_comparison fail = wrong free-tier counter).
    fire_and_forget(
        log_search(
            query=body.query, input_type="text", user_id=user_id,
            products_found=product_names, success=True,
            cost=result.get("metadata", {}).get("total_cost", 0),
            duration_ms=duration_ms,
            **(_partial_log_note(result) if _truth else {}), **_syn,
        ),
        label="log_search.text.post.success",
    )
    if user_id:
        if comparison_id_echo_enabled():
            # W3-2 (MB-NETWORK-CONTRACT-07): await ONLY the insert, so the
            # response can carry the id of the row it just wrote. The client
            # half is already shipped -- `SmartCompareApp/src/services/api.ts:413`
            # merges a persisted row id onto the payload under exactly this key
            # ("additive, shape-preserving") and `src/types/types.ts:289`
            # declares `comparison_id?: string` on ComparisonResult -- so this
            # is the missing backend half of a wired contract, not a new one.
            # Without it the feedback/analytics rows the client writes
            # afterwards carry no comparison_id and `vw_cohort_feedback_lift`
            # cannot join them.
            #
            # `persist_comparison` NEVER raises and never awaits anything but
            # the insert: a failed write (or a timeout at the bound) returns
            # None, the compare still succeeds, and the response carries an
            # honest `comparison_id: null`.
            comparison_id = await _persist_comparison_bounded(
                full_response=result, query=body.query,
                input_type="text", user_id=user_id,
            )
            result["comparison_id"] = comparison_id
            # The four follow-ups (savings-cache bust, cohort event, critique
            # persist, referral Loop 2) stay OFF the critical path exactly as
            # before. The LABEL is deliberately unchanged: same logical site,
            # and existing tests + log greps key on it.
            fire_and_forget(
                track_after_persist(
                    comparison_id, full_response=result, user_id=user_id,
                ),
                label="save_comparison.text.post",
            )
        else:
            # Flag OFF = today's exact pre-W3-2 path: nothing awaited on the
            # request path, no `comparison_id` key on the response. The
            # composite is now `persist_comparison` + `track_after_persist`,
            # which the composition tests pin as behaviourally identical.
            fire_and_forget(
                save_comparison_and_track_cohort(
                    full_response=result, query=body.query,
                    input_type="text", user_id=user_id,
                ),
                label="save_comparison.text.post",
            )
        # M13-37: daily/monthly were reserved atomically at the gate; only the
        # Supabase lifetime counter remains to be written (fire-and-forget).
        fire_and_forget(
            record_lifetime_comparison(user_id, user.get("access_token", "")),
            label="record_lifetime.text.post",
        )

    capture_result_status(result, "text")  # B1 (S80): flag read inside, per call
    _compare_runs.record_compare_run(result, "text")  # S81-22: flag read inside, per call
    return result


@router.get("/compare", dependencies=[Depends(require_paid_route_user)])
@limiter.limit("10/minute")
async def text_compare_get(
    request: Request,
    q: Optional[str] = Query(None, max_length=500, description="Legacy single-string query, e.g., 'iPhone 15 vs S24'"),
    product_a: Optional[str] = Query(None, max_length=80, description="Bundle B: explicit first product, paired with product_b"),
    product_b: Optional[str] = Query(None, max_length=80, description="Bundle B: explicit second product, paired with product_a"),
    region: str = Query("bahrain", max_length=20, description="GCC region for pricing"),
    specs: bool = Query(True, description="Include specifications"),
    reviews: bool = Query(True, description="Include reviews"),
    pros_cons: bool = Query(True, description="Include pros/cons"),
    nocache: bool = Query(False, description="Bypass cache for fresh data"),
    selected_category: Optional[str] = Query(None, max_length=40, description="User-selected category hint"),
    lang: Optional[str] = Query(None, max_length=8, description="UI language for generated prose (en|ar)"),
    user: Optional[Dict] = Depends(get_optional_user),
):
    """GET version of text comparison for easy testing.

    Dual-shape (Bundle B § 5.1) — matches the POST + streaming endpoints:
      - ?q=iPhone+15+vs+Galaxy+S24                     (legacy single-string)
      - ?product_a=iPhone+15&product_b=Galaxy+S24      (Bundle B pair)
    Sending both or neither raises 422. When the pair is provided, q is
    synthesized as "{product_a} vs {product_b}" so the orchestrator stays
    shape-agnostic.
    """
    has_pair = bool(product_a and product_a.strip() and product_b and product_b.strip())
    has_query = bool(q and q.strip())
    if has_pair and has_query:
        raise HTTPException(
            status_code=422,
            detail="Send EITHER q OR product_a+product_b, not both",
        )
    if not has_pair and not has_query:
        raise HTTPException(
            status_code=422,
            detail="Send product_a+product_b OR q",
        )
    explicit_pair = None
    if has_pair:
        explicit_pair = (product_a.strip(), product_b.strip())
        q = f"{product_a.strip()} vs {product_b.strip()}"
    _note_typed(q, product_a, product_b)  # LOG-RED-2

    service = get_comparison_service()
    start_time = time.time()
    # S81-10 (ENABLE_FRAGRANCE_ONLY_GATE, read first): rule 1 and the refusal budget
    # BEFORE the preferences read and the consume; the admin-key path is never gated.
    _gate = None
    if (_category_gate.fragrance_only_gate_enabled()
            and not getattr(request.state, "paid_route_admin", False)):
        _gate = await _category_gate.text_gate([q], user, route="text.get")

    # Fetch user preferences if authenticated
    user_prefs = None
    if user:
        prefs_result = await get_user_preferences(user["id"])
        if prefs_result.get("success") and prefs_result.get("preferences_completed"):
            user_prefs = prefs_result.get("preferences")

    if user and not user_prefs:
        logger.warning(
            f"[PREFS] Authenticated user {user.get('id', 'unknown')} has no preferences. "
            f"prefs_result: {prefs_result}"
        )

    # Usage gate for authenticated users. M13-37: atomic consume at the gate
    # (same TOCTOU fix as POST /compare).
    usage_consumed = False
    usage_consumed_keys = None  # S81-20: the consume's keys, exactly as returned
    if user and user.get("id"):
        usage_check = await consume_comparison_credit(
            user["id"], user.get("access_token", ""), **device_quota_kwargs()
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
                }
            )
        usage_consumed = usage_check.get("consumed", False)
        usage_consumed_keys = usage_check.get("consumed_keys")

    result = await service.compare_from_text(
        query=q,
        region=region,
        include_specs=specs,
        include_reviews=reviews,
        include_pros_cons=pros_cons,
        nocache=nocache,
        selected_category=selected_category,
        user_preferences=user_prefs,
        user_id=user.get("id") if user else None,
        explicit_pair=explicit_pair,
        **({"output_lang": _ol} if (_ol := normalize_output_lang(lang)) else {}),
        **({"fragrance_gate": _gate} if _gate is not None else {}),
        **({"kb_price_asof": True} if _kb_serve.client_price_asof(request) else {}),
        **({"price_size_cap": True} if _price_service.client_price_size(request) else {}),
    )

    duration_ms = int((time.time() - start_time) * 1000)

    _truth = search_log_truth_enabled()
    _syn = _search_log_synthetic_kwargs(request)
    # INC-R1 (flag read FIRST inside): the GET twin of the POST ask exit above.
    if _product_resolver.is_ask_refusal(result):
        await _resolver_ask_exit(result, request=request, user=user, query=q,
                                 input_type="text", usage_consumed=usage_consumed,
                                 consumed_keys=usage_consumed_keys, duration_ms=duration_ms,
                                 syn=_syn, where="text.get")
    if not result.get("success"):
        # Bundle D 2.B.6 WRAP: GET-handler failure-path log.
        if not _truth:
            fire_and_forget(
                log_search(
                    query=q, input_type="text",
                    user_id=user.get("id") if user else None,
                    success=False, error_message=result.get("error"),
                    duration_ms=duration_ms, **_syn,
                ),
                label="log_search.text.get.failure",
            )
        # M13-37: refund the gate-reserved credit on a failed comparison — BEFORE
        # _surface_comparison_failure, which RAISES for TIMEOUT/INSUFFICIENT_DATA/
        # generic (only CONTENT_UNAVAILABLE returns a dict), so a refund after it
        # is unreachable on the common cold-path failures.
        if usage_consumed and user and user.get("id"):
            fire_and_forget(
                refund_comparison_credit(user["id"]),
                label="usage_refund.text.get",
            )
        if _truth:
            # W4-13 T1 + R1: cost + floored message, AFTER the refund (C3/R2).
            fire_and_forget(
                log_search(
                    query=q, input_type="text",
                    user_id=user.get("id") if user else None,
                    success=False, error_message=_failure_log_message(result),
                    cost=_failure_log_cost(result),
                    duration_ms=duration_ms, **_syn,
                ),
                label="log_search.text.get.failure",
            )
        # WS1 (D2) — same code→surface mapping as the POST handler. TIMEOUT→503,
        # CONTENT_UNAVAILABLE→200 body, else→400. The old blanket 400 was the
        # bug that surfaced a hard-cap TIMEOUT as BAD_REQUEST with scary copy.
        surfaced = _surface_comparison_failure(result)
        if surfaced is not None:
            return surfaced

    # S81-20: the flag is read inside, FIRST; None OFF or on a supported body.
    _refusal = _rg.result_gate_refusal(result)
    if _refusal is not None:
        await _result_gate_exit(_refusal, request=request, user=user, query=q,
                                input_type="text", usage_consumed=usage_consumed,
                                consumed_keys=usage_consumed_keys, duration_ms=duration_ms,
                                syn=_syn, where="text.get")

    product_names = [f"{p.get('brand', '')} {p.get('name', '')}".strip()
                     for p in result.get("products", [])]

    user_id = user.get("id") if user else None

    # Fire-and-forget: log search + save history — Bundle D 2.B.6 WRAP.
    fire_and_forget(
        log_search(
            query=q, input_type="text", user_id=user_id,
            products_found=product_names, success=True,
            cost=result.get("metadata", {}).get("total_cost", 0),
            duration_ms=duration_ms,
            **(_partial_log_note(result) if _truth else {}), **_syn,
        ),
        label="log_search.text.get.success",
    )
    if user_id:
        if comparison_id_echo_enabled():
            # W3-2: the GET twin of the POST site above -- same contract, same
            # reasons. Echoing on POST alone would leave the two sync entry
            # points inconsistent.
            comparison_id = await _persist_comparison_bounded(
                full_response=result, query=q,
                input_type="text", user_id=user_id,
            )
            result["comparison_id"] = comparison_id
            fire_and_forget(
                track_after_persist(
                    comparison_id, full_response=result, user_id=user_id,
                ),
                label="save_comparison.text.get",
            )
        else:
            # Flag OFF = today's exact pre-W3-2 path (see the POST site).
            fire_and_forget(
                save_comparison_and_track_cohort(
                    full_response=result, query=q,
                    input_type="text", user_id=user_id,
                ),
                label="save_comparison.text.get",
            )
        # M13-37: daily/monthly reserved at the gate; write only lifetime here.
        fire_and_forget(
            record_lifetime_comparison(user_id, user.get("access_token", "")),
            label="record_lifetime.text.get",
        )

    capture_result_status(result, "text")  # B1 (S80): flag read inside, per call
    _compare_runs.record_compare_run(result, "text")  # S81-22: flag read inside, per call
    return result


@router.get("/compare/stream", dependencies=[Depends(require_paid_route_user)])
@limiter.limit("10/minute")
async def text_compare_stream(
    request: Request,
    q: Optional[str] = Query(None, max_length=500, description="Legacy single-string query, e.g., 'iPhone 15 vs S24'"),
    product_a: Optional[str] = Query(None, max_length=80, description="Bundle B: explicit first product, paired with product_b"),
    product_b: Optional[str] = Query(None, max_length=80, description="Bundle B: explicit second product, paired with product_a"),
    region: str = Query("bahrain", max_length=20, description="GCC region for pricing"),
    specs: bool = Query(True, description="Include specifications"),
    reviews: bool = Query(True, description="Include reviews"),
    pros_cons: bool = Query(True, description="Include pros/cons"),
    nocache: bool = Query(False, description="Bypass cache for fresh data"),
    selected_category: Optional[str] = Query(None, max_length=40, description="User-selected category hint"),
    lang: Optional[str] = Query(None, max_length=8, description="UI language for generated prose (en|ar)"),
    user: Optional[Dict] = Depends(get_optional_user),
):
    """SSE streaming version of text comparison. Returns Server-Sent Events.

    Dual-shape (Bundle B sec 5.1) — same mutual-exclusion rules as POST /compare:
      - ?q=iPhone+15+vs+Galaxy+S24                     (legacy single-string)
      - ?product_a=iPhone+15&product_b=Galaxy+S24      (Bundle B pair)
    Both shapes hit L1 + L3 identically. Pair shape forwards explicit_pair
    so the service skips parse_product_query().
    """
    # Dual-shape validation — surfaces before StreamingResponse construction
    # so clients get a clean 422, not a partial event stream.
    has_pair = bool(product_a and product_a.strip() and product_b and product_b.strip())
    has_query = bool(q and q.strip())
    if has_pair and has_query:
        raise HTTPException(
            status_code=422,
            detail="Send EITHER q OR product_a+product_b, not both",
        )
    if not has_pair and not has_query:
        raise HTTPException(
            status_code=422,
            detail="Send product_a+product_b OR q",
        )

    explicit_pair = None
    if has_pair:
        explicit_pair = (product_a.strip(), product_b.strip())
        q = f"{product_a.strip()} vs {product_b.strip()}"
    _note_typed(q, product_a, product_b)  # LOG-RED-2

    service = get_comparison_service()
    start_time = time.time()
    # S81-10 (ENABLE_FRAGRANCE_ONLY_GATE, read first): rule 1 and the refusal budget
    # BEFORE the preferences read and the consume, and before StreamingResponse, so a
    # refusal is a plain JSON 400 / 429; the admin-key path is never gated.
    _gate = None
    if (_category_gate.fragrance_only_gate_enabled()
            and not getattr(request.state, "paid_route_admin", False)):
        _gate = await _category_gate.text_gate([q], user, route="text.stream")

    # Fetch user preferences if authenticated
    user_prefs = None
    if user:
        prefs_result = await get_user_preferences(user["id"])
        if prefs_result.get("success") and prefs_result.get("preferences_completed"):
            user_prefs = prefs_result.get("preferences")

    if user and not user_prefs:
        logger.warning(
            f"[PREFS] Authenticated user {user.get('id', 'unknown')} has no preferences. "
            f"prefs_result: {prefs_result}"
        )

    # Usage gate for authenticated users. M13-37: atomic consume at the gate
    # (same TOCTOU fix as POST/GET /compare). usage_consumed is captured by the
    # event_generator closure so it can refund on a streaming error.
    usage_consumed = False
    usage_consumed_keys = None  # S81-20: the consume's keys, exactly as returned
    if user and user.get("id"):
        usage_check = await consume_comparison_credit(
            user["id"], user.get("access_token", ""), **device_quota_kwargs()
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
                }
            )
        usage_consumed = usage_check.get("consumed", False)
        usage_consumed_keys = usage_check.get("consumed_keys")

    # Bundle E Task 2.5 § Decision 8 — event-type contract documented here
    # so future readers see the wire shape without grep'ing the service.
    # The route handler is event-type-agnostic (lines below stream whatever
    # the orchestrator yields), so adding a new event type to
    # `compare_from_text_streaming()` requires no change here.
    #
    # Bundle E event types (orchestrator → client):
    #   status, specs, prices, reviews,
    #   first_paint          → "core dims ready, paint the UI"
    #   scores, verdict,
    #   settle_update        → `{field, new_value, source_rank}` (higher-trust
    #                          value arrived for a specific field; fade in)
    #   confidence_upgrade   → `{dimension_key, new_confidence}` (e.g. price
    #                          confidence promoted gray → emerald)
    #   settle_complete      → settle window closed, no more updates
    #   complete             → BACKWARD COMPAT — duplicate of settle_complete
    #                          for current EAS builds; remove in Bundle F
    #   error                → terminal failure event
    _BUNDLE_E_EVENT_TYPES = {  # noqa: F841 — kept as a doc breadcrumb
        "status", "specs", "prices", "reviews",
        "first_paint", "scores", "verdict",
        "settle_update", "confidence_upgrade",
        "settle_complete", "complete", "error",
    }

    _truth = search_log_truth_enabled()
    _syn = _search_log_synthetic_kwargs(request)

    async def event_generator() -> AsyncGenerator[str, None]:
        error_payload = None  # W4-13 T4: the LAST dict error event
        complete_response = None
        complete_after_client_gone = False
        had_error = False
        client_gone = False
        # W3-2: the id of the row this stream persisted, and whether the insert
        # was attempted at all. `user_id` is hoisted out of the `finally` (where
        # it used to be derived) because the persist now happens inside the loop.
        comparison_id = None
        persisted = False
        user_id = user.get("id") if user else None
        _s20_refusal = None  # S81-20: the refusal the FIRST terminal decided
        _rv_ask = None  # INC-R1: the resolver ask an error event carried

        # M13-35: the post-stream side effects (quota metering, history save,
        # analytics) MUST run even if the client drops the socket AFTER the
        # verdict/complete events — by then it already has the entire comparison
        # and the OpenAI/Serper spend is already made, so an early `return` on
        # disconnect was a free, repeatable metering bypass. The whole loop is
        # wrapped in try/finally, the final payload is captured BEFORE the
        # disconnect check, and a disconnect drains (not abandons) the generator
        # so the payload is fully captured. Side effects then fire in the finally,
        # keyed on whether the payload was produced.
        #
        # M18 CD-interactions-01: that drain also made the M13-37 refund
        # unreachable for a PRE-verdict drop — the generator ran to completion,
        # so `complete_response` was set and the finally took the METERING
        # branch, burning a free credit for a result the user never received.
        # `complete_after_client_gone` records WHEN the payload landed relative
        # to the client leaving: `client_gone` is set on the iteration the
        # disconnect is first observed, and the capture below runs before that
        # check on the same iteration, which is exactly why M13-35's post-verdict
        # case still meters.
        #
        # The orchestrator generator is BOUND (not inlined into the `async for`)
        # so Half B can close it explicitly. It is closed ONLY on the Half-B
        # abort path: with the flag OFF this route makes exactly the same calls
        # on `_stream` as it did before M18, so flag-OFF behaviour is unchanged.
        _stream = service.compare_from_text_streaming(
            query=q,
            region=region,
            include_specs=specs,
            include_reviews=reviews,
            include_pros_cons=pros_cons,
            nocache=nocache,
            selected_category=selected_category,
            user_preferences=user_prefs,
            user_id=user.get("id") if user else None,
            explicit_pair=explicit_pair,
            **({"output_lang": _ol} if (_ol := normalize_output_lang(lang)) else {}),
            **({"fragrance_gate": _gate} if _gate is not None else {}),
            **({"kb_price_asof": True} if _kb_serve.client_price_asof(request) else {}),
            **({"price_size_cap": True} if _price_service.client_price_size(request) else {}),
        )
        try:
            async for event_type, data in _stream:
                # Capture the final payload BEFORE the disconnect check. `complete`
                # is the canonical final-payload event; `settle_complete` is the
                # Bundle E equivalent emitted right after `verdict` and carries the
                # same payload — capturing it means a disconnect right after the
                # verdict still has the full response to meter + persist.
                if event_type in ("complete", "settle_complete"):
                    # S81-20 (flag read inside, FIRST): the FIRST terminal decides; the
                    # duplicate terminal reuses it, so both frames carry the same refusal.
                    if _s20_refusal is None and complete_response is None:
                        _s20_refusal = _rg.result_gate_refusal(data)
                    if _s20_refusal is not None:
                        data = _s20_refusal
                    if complete_response is None:
                        # Latch on the FIRST final payload: a settle_complete
                        # delivered while still connected pins this False even if
                        # the duplicate `complete` arrives post-disconnect.
                        complete_after_client_gone = client_gone
                        # W3-2 (MB-NETWORK-CONTRACT-07): the SSE stream is the
                        # mobile client's PRIMARY compare path, and `api.ts`
                        # hands the FIRST terminal payload straight to
                        # `onComplete` as the ComparisonResult (first-wins, A7).
                        # So the id has to be IN that payload before it is
                        # yielded -- which is why the insert moves out of the
                        # `finally` and up to here. It is the ROUTE, not the
                        # orchestrator: the orchestrator has seven terminal
                        # pairs and no id to echo.
                        #
                        # The gate below reproduces the `finally`'s metering
                        # condition EXACTLY, so M18 CD-interactions-01 is
                        # preserved: `not client_gone` is read at the same
                        # instant that latches `complete_after_client_gone`, and
                        # `had_error` is monotonic. A client that left BEFORE
                        # the final payload therefore still persists nothing,
                        # is still not metered, and is still refunded.
                        #
                        # Flag OFF (prod default) this whole block is skipped,
                        # `persisted` stays False, and the `finally` takes its
                        # composite arm -- today's exact pre-W3-2 stream path.
                        if (
                            comparison_id_echo_enabled()
                            and user_id and not client_gone and not had_error
                            and _s20_refusal is None
                        ):
                            comparison_id = await _persist_comparison_bounded(
                                full_response=data, query=q,
                                input_type="text_stream", user_id=user_id,
                            )
                            # DELIBERATE: True even when the insert returned
                            # None, so the terminal event carries
                            # `comparison_id: null` (key PRESENT, honest) rather
                            # than silently omitting it, which on the wire is
                            # indistinguishable from an anonymous compare.
                            # `track_after_persist`'s falsy gate then skips
                            # every follow-up.
                            persisted = True
                    if persisted and isinstance(data, dict):
                        # Both terminal events carry the SAME payload object in
                        # every one of the orchestrator's terminal pairs;
                        # setting the key on each is idempotent and survives a
                        # future split into distinct objects.
                        data["comparison_id"] = comparison_id
                    complete_response = data
                if event_type == "error":
                    had_error = True
                    if _product_resolver.is_ask_refusal(data):  # INC-R1 (flag read FIRST)
                        _rv_ask = data
                    if isinstance(data, dict):
                        error_payload = data
                        # W4-9 R2(d) — SSE floor, symmetric with the sync
                        # `_surface_comparison_failure` allowlist: a CODELESS
                        # error payload whose message is not a reviewed
                        # sentence is a leaked exception -> the unified
                        # envelope. Coded events are never rewritten.
                        if (
                            not data.get("code")
                            and not _is_codeless_safe_message(data.get("error"))
                        ):
                            data["error"] = INTERNAL_ERROR_FRIENDLY_MESSAGE
                            data["code"] = "INTERNAL_ERROR"
                        # W4-9 — the orchestrator has no Request, so the ROUTE
                        # stamps the correlation id onto error events only,
                        # only when absent (the error_handler envelope
                        # contract). Double getattr: a request double without
                        # `.state` must not crash the stream.
                        if "request_id" not in data:
                            data["request_id"] = getattr(
                                getattr(request, "state", None),
                                "request_id",
                                "unknown",
                            )

                if client_gone:
                    # Client already left: keep draining so the final payload is
                    # captured, but stop pushing bytes to a dead socket.
                    continue
                if await request.is_disconnected():
                    logger.info("[SSE] Client disconnected during stream for query: %s", typed_text_tag(q))
                    client_gone = True
                    if complete_response is None and preverdict_disconnect_abort_enabled():
                        # Half B (dark): nobody will read this comparison, so stop
                        # driving the orchestrator instead of paying for its
                        # default-unbounded verdict/critique/moderation tail. A
                        # bare `break` is NOT enough — leaving an `async for` does
                        # not call aclose(), and CPython's async-generator
                        # finalizer runs the orchestrator's finally later and
                        # non-deterministically. Closing here throws GeneratorExit
                        # into it now, so M13-30's `_get_price` finally cancels its
                        # prefetch tasks at the break.
                        await _stream.aclose()
                        break
                    continue

                yield f"event: {event_type}\ndata: {json.dumps(data, default=str)}\n\n"
        finally:
            # Fire-and-forget logging once the stream (or the client) is done.
            duration_ms = int((time.time() - start_time) * 1000)

            if (_s20_refusal is not None and complete_response is _s20_refusal
                    and not had_error and not complete_after_client_gone):
                # S81-20 (R-A3, GC-7): a delivered refusal terminal is a non-delivery.
                # ONE fire-and-forget settlement (budget read -> refund or keep ->
                # count -> the row); nothing is awaited here. No save, no lifetime,
                # no B1 message.
                fire_and_forget(
                    _s20_stream_settle(
                        _s20_refusal, request=request, user=user, query=q,
                        usage_consumed=usage_consumed,
                        consumed_keys=usage_consumed_keys,
                        duration_ms=duration_ms, syn=_syn,
                    ),
                    label="usage_refund.text_stream.result_gate",
                )
                logger.info("[RESULT_GATE] refused input=%s reason=%s", "text_stream",
                            _s20_refusal.get("reason"))
            elif complete_response and not had_error and not complete_after_client_gone:
                if (
                    _truth and isinstance(complete_response, dict)
                    and complete_response.get("success") is False
                ):
                    # W4-13 T3: a success:False TERMINAL payload (STREAM_TIMEOUT /
                    # INSUFFICIENT_DATA / moderation refusal) is a FAILURE row.
                    # The billing below is UNCHANGED (CD-wave-diffs-02 = W4-13b).
                    fire_and_forget(
                        log_search(
                            query=q, input_type="text_stream", user_id=user_id,
                            success=False,
                            error_message=(
                                _failure_log_message(complete_response)
                                or complete_response.get("code")
                                or "Streaming comparison failed"
                            ),
                            cost=_failure_log_cost(complete_response),
                            duration_ms=duration_ms, **_syn,
                        ),
                        label="log_search.text_stream.terminal_failure",
                    )
                else:
                    product_names = [
                        f"{p.get('brand', '')} {p.get('name', '')}".strip()
                        for p in complete_response.get("products", [])
                    ]
                    # Bundle D 2.B.6 WRAP: post-stream analytics; silent fail = wrong
                    # KPI numbers + missing history rows.
                    fire_and_forget(
                        log_search(
                            query=q, input_type="text_stream", user_id=user_id,
                            products_found=product_names, success=True,
                            cost=complete_response.get("metadata", {}).get("total_cost", 0),
                            duration_ms=duration_ms,
                            **(_partial_log_note(complete_response) if _truth else {}),
                            **_syn,
                        ),
                        label="log_search.text_stream.success",
                    )
                if user_id:
                    # W3-2. The LABEL is deliberately the same on BOTH arms --
                    # same logical site, and existing tests + log greps key on
                    # it. Which arm runs is decided by the flag, one level up:
                    #
                    #   persisted True  <- ENABLE_COMPARISON_ID_ECHO ON. The
                    #     insert already ran (awaited, bounded) immediately
                    #     before the terminal event was yielded, so only the
                    #     four follow-ups are left. A None `comparison_id` here
                    #     is the honest-null case; `track_after_persist` gates
                    #     on it and does nothing.
                    #   persisted False <- ENABLE_COMPARISON_ID_ECHO OFF (prod
                    #     default): the hoisted block never ran, so this is
                    #     today's exact pre-W3-2 path -- the whole composite,
                    #     fire-and-forget, under the UNCHANGED M18
                    #     CD-interactions-01 gate above. This arm is NOT dead
                    #     code; it is the shipped path.
                    if persisted:
                        fire_and_forget(
                            track_after_persist(
                                comparison_id, full_response=complete_response,
                                user_id=user_id,
                            ),
                            label="save_comparison.text_stream",
                        )
                    else:
                        fire_and_forget(
                            save_comparison_and_track_cohort(
                                full_response=complete_response, query=q,
                                input_type="text_stream", user_id=user_id,
                            ),
                            label="save_comparison.text_stream",
                        )
                    # M13-37: daily/monthly reserved at the gate; lifetime only here.
                    fire_and_forget(
                        record_lifetime_comparison(user_id, user.get("access_token", "")),
                        label="record_lifetime.text_stream",
                    )
                # B1 (S80): the status message for a DELIVERED success terminal only --
                # inside the M18 CD-interactions-01 gate above (a terminal the client
                # never received is refunded, not delivered), never for a success:False
                # terminal. Synchronous; no fire_and_forget label.
                if isinstance(complete_response, dict) and complete_response.get("success") is True:
                    capture_result_status(complete_response, "text_stream")
                    _compare_runs.record_compare_run(complete_response, "text_stream")  # S81-22: plain call, no await
            elif had_error and _rv_ask is not None:
                # INC-R1 (R1-R9 / R1-R10): the resolver ask is a non-delivery: ONE
                # fire-and-forget settlement (budget read -> refund with the consume's keys
                # or keep -> count -> the row); nothing is awaited here. No save, no lifetime.
                fire_and_forget(
                    _resolver_stream_settle(
                        _rv_ask, request=request, user=user, query=q,
                        usage_consumed=usage_consumed, consumed_keys=usage_consumed_keys,
                        duration_ms=duration_ms, syn=_syn,
                    ),
                    label="usage_refund.text_stream.resolver:placeholder_identity",
                )
            elif had_error:
                # Bundle D 2.B.6 WRAP: failure-path log on streaming.
                if not _truth:
                    fire_and_forget(
                        log_search(
                            query=q, input_type="text_stream", user_id=user_id,
                            success=False, error_message="Streaming comparison failed",
                            duration_ms=duration_ms, **_syn,
                        ),
                        label="log_search.text_stream.failure",
                    )
                # M13-37: the stream errored after the gate reserved a credit —
                # refund it so a failed comparison does not burn a daily credit.
                if usage_consumed and user_id:
                    fire_and_forget(
                        refund_comparison_credit(user_id),
                        label="usage_refund.text_stream",
                    )
                if _truth:
                    # W4-13 T4 + R1: the event's own (already floored) text + its
                    # cost, AFTER the refund (C3/R2).
                    _ep_msg = _failure_log_message(error_payload)
                    fire_and_forget(
                        log_search(
                            query=q, input_type="text_stream", user_id=user_id,
                            success=False,
                            error_message=(
                                _ep_msg if isinstance(_ep_msg, str) and _ep_msg
                                else "Streaming comparison failed"
                            ),
                            cost=_failure_log_cost(error_payload),
                            duration_ms=duration_ms, **_syn,
                        ),
                        label="log_search.text_stream.failure",
                    )
            else:
                # M13-37 parity: no metered final payload and no explicit error
                # event — a mid-stream raise, a cancel (this finally runs on
                # CancelledError/GeneratorExit too), or (M18) a payload that only
                # landed AFTER the client was already gone, whether the generator
                # drained to it or Half B closed it. The gate reserved a credit
                # that was never metered, so refund it — matching
                # the legacy record-only-on-success behaviour and closing the last
                # leak the POST/GET fix left on the streaming route.
                if usage_consumed and user_id:
                    fire_and_forget(
                        refund_comparison_credit(user_id),
                        label="usage_refund.text_stream.incomplete",
                    )
                if _truth:
                    # W4-13 T5: ONE failure row, keyed on client_gone (C4), AFTER
                    # the refund (C3). Runs on CancelledError/GeneratorExit too.
                    fire_and_forget(
                        log_search(
                            query=q, input_type="text_stream", user_id=user_id,
                            success=False,
                            error_message=(
                                "client_gone_before_complete" if client_gone
                                else "stream_incomplete"
                            ),
                            cost=_failure_log_cost(complete_response or {}),
                            duration_ms=duration_ms, **_syn,
                        ),
                        label="log_search.text_stream.incomplete",
                    )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/quick", dependencies=[Depends(require_paid_route_admin)])
@limiter.limit("10/minute")
async def quick_compare(request: Request, body: QuickCompareRequest):
    """
    Quick comparison when you already know both product names.

    Example:
    {
        "product1": "iPhone 15 Pro",
        "product2": "Samsung Galaxy S24 Ultra",
        "region": "bahrain"
    }
    """
    # M13-03: anonymous freemium gate (dark, ENABLE_ANON_USAGE_GATE default OFF).
    # This is an unauthenticated endpoint that runs a full paid comparison, so a
    # caller could bypass the 3-lifetime/10-monthly tier by never signing in.
    # With the flag ON we meter anonymous callers by their (regex-validated)
    # X-Device-Fingerprint. Flag-OFF leaves device_fp None -> byte-identical.
    device_fp = None
    if anon_usage_gate_enabled():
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

    query = f"{body.product1} vs {body.product2}"
    _note_typed(query, body.product1, body.product2)  # LOG-RED-2
    _start = time.time()
    _truth = search_log_truth_enabled()

    service = get_comparison_service()
    try:
        result = await service.compare_from_text(
            query=query,
            region=body.region,
            include_specs=True,
            include_reviews=True,
            include_pros_cons=True,
            **({"kb_price_asof": True} if _kb_serve.client_price_asof(request) else {}),
        )
    except Exception:
        if _truth:
            # W4-13 T9: a constant, never str(e).
            fire_and_forget(
                log_search(
                    query=query, input_type="text", success=False,
                    error_message="quick_compare_exception", cost=0.0,
                    duration_ms=int((time.time() - _start) * 1000),
                    **_search_log_synthetic_kwargs(request),
                ),
                label="log_search.text.quick.exception",
            )
        raise

    if not result.get("success"):
        if _truth:
            # W4-13 T9 + R1: cost + the W4-9-floored message.
            fire_and_forget(
                log_search(
                    query=query, input_type="text", success=False,
                    error_message=_failure_log_message(result),
                    cost=_failure_log_cost(result),
                    duration_ms=int((time.time() - _start) * 1000),
                    **_search_log_synthetic_kwargs(request),
                ),
                label="log_search.text.quick.failure",
            )
        raise HTTPException(
            status_code=400,
            detail=result.get("error", "Comparison failed")
        )

    if device_fp:
        fire_and_forget(record_anon_comparison(device_fp), label="record_anon.quick")

    if _truth:
        # W4-13 T9: the delivery row, after the metering above.
        fire_and_forget(
            log_search(
                query=query, input_type="text",
                products_found=_log_products_found(result),
                success=True,
                cost=_success_log_cost(result),
                duration_ms=int((time.time() - _start) * 1000),
                **_partial_log_note(result),
                **_search_log_synthetic_kwargs(request),
            ),
            label="log_search.text.quick.success",
        )

    return result


async def _note_priced_product(request: Request) -> None:
    """LOG-RED-2: notes the product and the variant of the address before the other dependencies
    and the limiter, whose line prints the path."""
    typed_text.note("a", request.path_params.get("product"))
    typed_text.note("a", request.query_params.get("variant"))


@router.get(
    "/prices/{product}",
    dependencies=[Depends(_note_priced_product), Depends(require_paid_route_admin)],
)
# W2-1 (LS-RATELIMIT-KEY-02 = CR-SECURITY-06), flag-gated so flag OFF is
# byte-identical. `Limiter(...)` at `rate_limiter.py:125` passes no `key_style`
# and slowapi's default is `"url"`, so this route's bucket is scoped to
# `request["path"]` -- i.e. the PRODUCT STRING is part of the key. MEASURED: 25
# distinct product strings produce ZERO 429s and 25 real paid price
# resolutions, while 25 requests for the SAME string produce 5. The GLOBAL
# `key_style` fix belongs to W1-5 (LS-RATELIMIT-KEY-01) because it re-buckets
# EVERY path-parameterised route; here we take the route-local half only, via
# an explicit `shared_limit` scope. Exactly ONE of the two limits is live per
# request -- `exempt_when` is evaluated per call -- so flag OFF keeps today's
# url-keyed 20/minute untouched and flag ON replaces it with the same ceiling
# on a bucket the caller cannot vary.
@limiter.shared_limit(
    "20/minute",
    scope="text_prices_route",
    exempt_when=_paid_route_metering_disabled,
)
@limiter.limit("20/minute", exempt_when=paid_route_metering_enabled)
async def get_gcc_prices(
    request: Request,
    product: str = Path(..., max_length=100),
    variant: Optional[str] = Query(None, max_length=50, description="Product variant, e.g., '256GB'")
):
    """
    Get prices for a product across all GCC regions.
    
    Example: /api/v1/text/prices/iPhone%2015%20Pro?variant=256GB
    
    Returns prices in: Bahrain, Saudi Arabia, UAE, Kuwait, Qatar, Oman
    """
    # W2-1: this endpoint runs the full paid price cascade (Serper + GPT +
    # render tiers) for an ANONYMOUS caller, uncounted. It has ZERO client
    # callers -- the only references are its own docstring, `scs.py`, the
    # CLAUDE.md Serper-rotation liveness probe and a test -- and its sibling
    # measurement route `GET /text/price-kpi` was already admin-gated by
    # M13-03. Same class, same treatment: `X-Admin-Key`, not metering.
    #
    # The header is read off `request.headers` INSIDE the flag branch rather
    # than declared as a `Header(...)` dependency, for two reasons: a declared
    # parameter would change the flag-OFF OpenAPI surface (and 422 a missing
    # header instead of 403) -- the trap issue #55 hit with a `Query` param --
    # and a dependency resolves BEFORE the slowapi wrapper, which would make
    # the route-keyed limit above unreachable. `verify_admin_key` itself is
    # reused verbatim, so the 403 envelope and the `hmac.compare_digest`
    # comparison are exactly the admin routes'.
    if paid_route_metering_enabled():
        verify_admin_key(request.headers.get("x-admin-key", ""))

    # Parse product string to extract brand/name
    parts = product.strip().split(" ", 1)
    if len(parts) == 1:
        brand = ""
        name = parts[0]
    else:
        # Common brand detection
        known_brands = ["apple", "samsung", "google", "sony", "lg", "huawei", "xiaomi", "oppo", "vivo", "oneplus"]
        if parts[0].lower() in known_brands:
            brand = parts[0]
            name = parts[1] if len(parts) > 1 else ""
        else:
            brand = ""
            name = product
    
    search_query = f"{brand} {name} {variant or ''}".strip()
    typed_text.note("a", search_query)  # LOG-RED-2
    
    result = await get_regional_prices(brand, name, variant, search_query)

    return {
        "product": product,
        "variant": variant,
        "search_query": search_query,
        **result
    }


@router.get("/price-kpi")
@limiter.limit("30/minute")
async def price_kpi(
    request: Request,
    q: str = Query(..., max_length=200, description="Single-product query"),
    region: str = Query("bahrain", max_length=20),
    nocache: bool = Query(True, description="Bypass cache (COLD KPI); false = WARMED"),
    _admin: bool = Depends(verify_admin_key),
):
    """SINGLE-PRODUCT price resolution for the usable_exact_genuine KPI (external
    review #1). The KPI cannot use /compare (it rejects a query resolving to <2
    products). This runs the REAL parser (`parse_product_query`) + the full price
    cascade (`_get_price`) + the `is_price_showable(enforce_correctness=True)`
    display backstop, and returns a ``{products: [{price}]}`` body the KPI harness
    reads at index 0 — so the metric is measured through the real ASGI app + parser,
    not a fabricated mock. Internal/measurement surface; rate-limited.
    """
    from app.services.extraction_service import parse_product_query
    from app.services.price_service import (
        is_price_showable, make_pending_price, public_price_view,
        _infer_category_from_query,
    )
    service = get_comparison_service()
    try:
        parsed, _usage = await parse_product_query(q)
    except Exception:  # noqa: BLE001 — a parser failure falls back to a naive single product
        parsed = {}
    products = (parsed or {}).get("products") or []
    p0 = products[0] if products else {}
    brand = (p0.get("brand") or "").strip()
    name = (p0.get("name") or q).strip()
    variant = p0.get("variant")
    category = (p0.get("category") or _infer_category_from_query(q) or "other")
    search_query = (f"{brand} {name} {variant or ''}".strip()) or q
    full_name = (f"{brand} {name}".strip()) or q

    price = await service._get_price(brand, name, variant, region, search_query, nocache, category)

    showable = (
        isinstance(price, dict)
        and price.get("unavailable") is not True
        and is_price_showable(full_name, price, category, enforce_correctness=True)
    )
    if not showable:
        price = make_pending_price(
            currency=(price.get("currency") if isinstance(price, dict) else None) or "BHD",
            reason="pending_genuine",
        )

    public = public_price_view(price)
    return {
        "success": True,
        "query": q,
        "category": category,
        "products": [{"brand": brand, "name": name, "category": category, "price": public}],
        # `overview.products[0].price` is the shape the KPI's usable_exact_genuine_for_product reads.
        "overview": {"products": [{"price": public}]},
    }


# ============================================
# Issue #55 — DELETE /text/cache actually clears what the LIVE price path wrote
# ============================================
# The flush is the documented remedy for a poisoned price, but it deleted the
# LEGACY size-agnostic `get_price_cache_key(...)` while `_get_price` keys L1 with
# `build_size_aware_price_cache_key(...)`. It also never touched the 30-day
# `nogenuine:{price_key}` sentinel or the L2 `product_prices` row that
# `_get_price` re-promotes into L1 on the very next request — and it reported
# `"deleted": true` regardless, because `delete_cached` returns True for any
# Redis call that does not raise. An operator believed the cache was clear when
# it was not.

FLUSH_REGION = "bahrain"
# Upper bound on the operator's `category` chip (see `flush_product_cache`).
# Enforced ONLY on the flagged path — a declared `Query(max_length=...)` would
# enforce it with the flag off too, which is not what merge-base 76ace90 did.
FLUSH_CATEGORY_MAX_LEN = 64


def flush_live_price_key_enabled() -> bool:
    """True iff DELETE /text/cache clears the keys the LIVE price path writes
    (issue #55, default OFF).

    Flag ON: the flush also deletes the size-aware L1 price key(s) that
    `structured_comparison_service._get_price` actually writes, the
    `nogenuine:` sentinel derived from each of them, and the L2
    `product_prices` rows for the flushed region — and reports, per key,
    whether a readable value was present before the delete.

    Flag OFF: byte-identical to the pre-#55 route — the same three legacy keys,
    the same `{"key": ..., "deleted": ...}` shape, the same top-level body, no
    Supabase call and no extra Redis read. (The tuple-unpack repair above the
    branch is the ONE unflagged change; see its comment.)

    Read PER CALL from `os.getenv` (the `price_service.exact_gate_enabled`
    idiom) so Railway flips it without a restart; never cached at import.
    """
    return os.getenv("ENABLE_FLUSH_LIVE_PRICE_KEY", "").strip().lower() in (
        "true", "1", "yes", "on",
    )


def _flush_price_cache_keys(
    brand: str, name: str, variant: Optional[str], region: str,
    q: str, product_info: Optional[Dict[str, Any]] = None,
    category: Optional[str] = None,
) -> List[str]:
    """Every L1 price key this product could be cached under, most-live first.

    Ordered + de-duplicated (a sizeless/qualifierless product collapses all of
    them onto ONE key — `build_size_aware_price_cache_key` falls back to the
    legacy builder when no identity token is found — so the caller issues a
    single delete, not four).

    1. The LIVE key: the same builder, `search_query` and canonicalized
       `category` `_fetch_product_data` -> `_get_price` uses, so the identity
       token (EDP / 100ml / 256GB / FE) matches the poisoned entry. The
       `category` here is the PARSER's own value — see the mirror notes at the
       call below.
    1b. The CHIP key: rung 1 again under the operator's `category` chip, when
       they supplied one. An ADDITIONAL candidate, never a replacement for rung
       1: the chip is a GUESS about a decision the operator cannot observe
       (`_resolve_pair_category` honours it only when the LLM emitted "other",
       and lets the LLM's own category win otherwise), so keying rung 1 off it
       deleted a key nothing had been written under whenever the guess was
       wrong. When the chip canonicalizes to the parser's category the two
       collapse onto one key and no duplicate delete is issued.
    2. The raw-`q` key: the operator's own query text under the best-effort
       `_infer_category_from_query`, in case the parser normalized an axis out
       of `search_query`/`category` that the raw query still carries.
    3. The LEGACY size-agnostic key, so an entry warmed before the size-aware
       key existed is still cleared.

    Deleting a superset is safe: every candidate is a price key for THIS
    product+region — nothing here can reach a different product's slot.
    """
    from app.services.extraction_service import (
        get_price_cache_key, canonicalize_category,
    )
    from app.services.price_service import (
        build_size_aware_price_cache_key, _infer_category_from_query,
    )

    info = product_info or {}
    keys: List[str] = []

    def _add(key: Optional[str]) -> None:
        if key and key not in keys:
            keys.append(key)

    # Mirrors `structured_comparison_service._fetch_product_data` — and the two
    # ways it did NOT, both found by the flag-discipline review of the first
    # #55 commit and both provable now that the tests DRIVE the live writer
    # instead of re-running this recipe:
    #
    # (a) CATEGORY. The live path may not key under the parser's category.
    #     `_resolve_pair_category` resolves the PAIR category — and on the `q=`
    #     path it returns the user's chip whenever the LLM emitted "other" —
    #     then the A3 write-back (`_p["category"] = category_used`) stamps that
    #     onto EVERY product dict BEFORE `_fetch_product_data` canonicalizes it.
    #     So an electronics-chip query the LLM called "other" writes its L1
    #     entry under "electronics" while the parser's own dict still says
    #     "other".
    #     BUT the operator cannot know WHICH happened: `_resolve_pair_category`
    #     lets the LLM's category win whenever it is not "other" and honours the
    #     chip only when the LLM abstained, and neither outcome is visible from
    #     outside. A chip that REPLACED rung 1 therefore deleted a key nothing
    #     had ever been written under every time the guess went the other way —
    #     the poisoned entry survived and the route still answered
    #     `success: true` with empty `notes`, which is exactly the dishonesty
    #     the rest of this route exists to remove (cache-truth review #55/P2).
    #     So the chip ADDS a candidate (rung 1b) and never displaces rung 1;
    #     both keys are price keys for THIS product+region, so deleting both is
    #     as safe as deleting either, and when the chip canonicalizes to the
    #     parser's category `_add` collapses them onto one.
    # (b) SEARCH_QUERY. `_fetch_product_data` uses `.get(key, default)`, so a
    #     PRESENT-but-falsy `search_query` stays falsy and the identity text is
    #     "" — `or` replaced it with the brand-carrying fallback and produced a
    #     different token (a brand whose words hit the qualifier set is enough).
    #     Mirrored exactly, `or` -> the two-arg `.get`.
    search_query = info.get("search_query", f"{brand} {name} {variant or ''}")
    _add(build_size_aware_price_cache_key(
        brand, name, variant, region, search_query,
        category=canonicalize_category(info.get("category")),
    ))
    if category:
        _add(build_size_aware_price_cache_key(
            brand, name, variant, region, search_query,
            category=canonicalize_category(category),
        ))
    _add(build_size_aware_price_cache_key(
        brand, name, variant, region, q,
        category=_infer_category_from_query(q),
    ))
    _add(get_price_cache_key(brand, name, variant, region))
    return keys


def _flush_delete_key(key: str) -> Dict[str, Any]:
    """Delete one cache key and report HONESTLY what happened.

    `delete_cached` returns True for any Redis call that does not raise, so it
    cannot tell "removed a poisoned entry" from "the key was never there".
    `existed` is a pre-delete read: True = a readable JSON value was present.
    """
    from app.services.cache_service import delete_cached, get_cached
    try:
        existed = get_cached(key) is not None
    except Exception:  # noqa: BLE001 — an unreadable probe must not fail the flush
        existed = None
    return {"key": key, "existed": existed, "deleted": delete_cached(key)}


async def _flush_l2_price_rows(price_keys: List[str], region: str) -> List[Dict[str, Any]]:
    """Delete the L2 `product_prices` rows for each price key in `region`.

    Without this the row survives and `_get_price` re-promotes it into L1 on the
    very next request, so the flush would undo itself. `migrations/012` defines
    only `prices_select` / `prices_insert` policies — the service-role admin
    client bypasses RLS, so REPORT the affected row count rather than assume the
    delete landed, and never let a Supabase failure 500 the route.
    """
    from app.services.database_service import get_admin_supabase_client
    from app.utils.db_offload import run_db

    out: List[Dict[str, Any]] = []
    for key in price_keys:
        entry: Dict[str, Any] = {"product_key": key, "region": region}
        try:
            client = get_admin_supabase_client()
            # Both loop-varying names are bound as defaults so the thunk cannot
            # close over a later iteration's value (run_db may run it on a
            # worker thread when ENABLE_SYNC_DB_OFFLOAD is on).
            response = await run_db(lambda c=client, k=key: (
                c.table("product_prices")
                .delete()
                .eq("product_key", k)
                .eq("region", region)
                .execute()
            ))
            rows = getattr(response, "data", None)
            entry["ok"] = True
            # None = the client returned no representation; the delete may still
            # have landed. Reported as unknown, never as 0.
            entry["rows_deleted"] = len(rows) if isinstance(rows, list) else None
        except Exception as e:  # noqa: BLE001 — reported, not raised (issue #55)
            logger.warning("[FLUSH] L2 product_prices delete failed for %s: %s", key, e)
            entry["ok"] = False
            entry["rows_deleted"] = None
            entry["error"] = str(e)[:300]
        out.append(entry)
    return out


@router.delete("/cache")
async def flush_product_cache(
    request: Request,
    q: str = Query(..., max_length=500, description="Product query, e.g., 'rtx 3090'"),
    _admin: bool = Depends(verify_admin_key),
):
    """
    Flush cached price/specs/reviews for a product.
    Useful after fixing pricing bugs to clear stale data.
    """
    # The operator's category CHIP (issue #55): the live price path keys under
    # the PAIR-resolved category — which is the chip whenever the LLM emitted
    # "other" — so passing it makes the flush target ONE MORE key, the one that
    # was actually written in that case. It ADDS a candidate rung, it does not
    # replace the parser-category rung: the operator cannot see whether the LLM
    # abstained, so a chip that displaced rung 1 simply moved the miss (see
    # `_flush_price_cache_keys` note (a)). It is read from the RAW query string
    # rather than declared as a `Query(...)` parameter because a declared
    # parameter is flag-INDEPENDENT:
    # FastAPI validates it and publishes it whatever ENABLE_FLUSH_LIVE_PRICE_KEY
    # says. The first version of this fix declared
    # `category: Optional[str] = Query(None, max_length=64, ...)` and so broke
    # flag-OFF byte-identity two ways, both MEASURED at HEAD vs merge-base
    # 76ace90 with the flag off (fix-wave-2 review, issue #55):
    #   * `?q=...&category=<65 chars>` -> 422 VALIDATION_ERROR, where base
    #     performed the legacy flush and returned 200 (base declares only `q`,
    #     so FastAPI ignored the unknown `category` entirely);
    #   * GET /openapi.json listed the route's parameters as
    #     ['q', 'category', 'x-admin-key'] instead of base's ['q', 'x-admin-key']
    #     — the published API surface moved with the flag off.
    # `request.query_params.get()` reproduces FastAPI's own scalar-query-param
    # semantics exactly — it IS the call FastAPI makes for a non-sequence param
    # (`dependencies.utils._get_multidict_value` -> `values.get(alias)`), so a
    # repeated `?category=a&category=b` resolves to the same value here as it
    # did when the parameter was declared (Starlette's ImmutableMultiDict.get
    # returns the LAST occurrence — MEASURED, and pinned in the tests), and a
    # present-but-empty `category=` stays `""`, which the key builder treats as
    # absent. Meanwhile the OFF path's signature, validation and published
    # schema stay byte-identical to base.
    # `request` itself is a FastAPI-injected parameter, absent from the schema.
    category: Optional[str] = None
    if flush_live_price_key_enabled():
        category = request.query_params.get("category")
        if category is not None and len(category) > FLUSH_CATEGORY_MAX_LEN:
            # The bound the declared parameter used to carry, now enforced on
            # the flagged path only — and, like the declared version, BEFORE the
            # LLM `parse_product_query` call below, so a junk chip costs nothing.
            return {
                "success": False,
                "error": (
                    f"category must be at most {FLUSH_CATEGORY_MAX_LEN} characters"
                ),
            }

    from app.services.extraction_service import (
        parse_product_query, get_price_cache_key, get_specs_cache_key, get_reviews_cache_key
    )
    from app.services.cache_service import delete_cached

    parsed = await parse_product_query(q + " vs placeholder")
    # UNFLAGGED defect repair (issue #55): `parse_product_query` returns
    # `(result, usage)` — every other caller unpacks the tuple, this one did
    # not, so `parsed.get(...)` raised AttributeError and the endpoint 500'd on
    # EVERY real call. (The existing admin-auth test passed only because its
    # mock returns a bare dict.) There is no legitimate input for which the old
    # line returned anything at all, so there is no behaviour to preserve; the
    # unpack is tolerant of both shapes so a dict-returning mock still works.
    if isinstance(parsed, tuple):
        parsed = parsed[0] if parsed else {}
    if not isinstance(parsed, dict):
        parsed = {}
    products = parsed.get("products", [])
    if not products:
        return {"success": False, "error": "Could not parse product name"}

    p = products[0]
    brand, name, variant = p["brand"], p["name"], p.get("variant")

    if not flush_live_price_key_enabled():
        keys = {
            "price": get_price_cache_key(brand, name, variant, FLUSH_REGION),
            "specs": get_specs_cache_key(brand, name, variant),
            "reviews": get_reviews_cache_key(brand, name, variant),
        }

        deleted = {}
        for label, key in keys.items():
            deleted[label] = {"key": key, "deleted": delete_cached(key)}

        return {"success": True, "product": f"{brand} {name}", "flushed": deleted}

    from app.services.price_service import negative_cache_key
    from app.services import cache_service

    price_keys = _flush_price_cache_keys(
        brand, name, variant, FLUSH_REGION, q, p, category=category,
    )

    flushed: Dict[str, Any] = {
        # `price` stays the LIVE key so an existing consumer reading
        # flushed.price.key now sees the key the price path actually writes.
        "price": _flush_delete_key(price_keys[0]),
        "price_additional": [_flush_delete_key(k) for k in price_keys[1:]],
        "negative_cache": [
            _flush_delete_key(negative_cache_key(k)) for k in price_keys
        ],
        "specs": _flush_delete_key(get_specs_cache_key(brand, name, variant)),
        "reviews": _flush_delete_key(get_reviews_cache_key(brand, name, variant)),
    }

    l2 = await _flush_l2_price_rows(price_keys, FLUSH_REGION)

    cache_configured = bool(getattr(cache_service, "redis_client", None))

    # Every L1 row this response reports on, flattened. `success` must not
    # outrank the weakest of them: `delete_cached` returns False when the Redis
    # DELETE raises (an Upstash 5xx / timeout), so with Redis CONFIGURED the old
    # expression — L2 rows only — still said `success: true` while the poisoned
    # key was still readable. That is the very failure this route exists to
    # stop, one level down (cache-coherence review finding #4).
    _l1_rows: List[Dict[str, Any]] = [
        flushed["price"],
        *flushed["price_additional"],
        *flushed["negative_cache"],
        flushed["specs"],
        flushed["reviews"],
    ]
    _l1_failed = [row["key"] for row in _l1_rows if row.get("deleted") is not True]

    notes: List[str] = []
    if not cache_configured:
        notes.append(
            "Redis is not configured in this process — no L1 key was removed."
        )
    elif _l1_failed:
        # Named, not counted: the operator has to know WHICH key survived.
        notes.append(
            "L1 delete FAILED for " + ", ".join(_l1_failed) + " — Redis IS "
            "configured, so the entry may still be readable; re-run the flush."
        )
    if any(not row.get("ok") for row in l2):
        notes.append(
            "One or more L2 product_prices deletes FAILED; the stale row can be "
            "re-promoted into L1 on the next request."
        )
    if any(row.get("ok") and row.get("rows_deleted") is None for row in l2):
        notes.append(
            "An L2 delete returned no row representation — the affected row "
            "count is UNKNOWN, not zero."
        )

    return {
        # Honest: False the moment any leg of the flush could not be completed —
        # including a single L1 delete that did not land.
        "success": (
            cache_configured
            and not _l1_failed
            and all(row.get("ok") for row in l2)
        ),
        "product": f"{brand} {name}",
        "region": FLUSH_REGION,
        "flushed": flushed,
        "l2_product_prices": l2,
        "cache_configured": cache_configured,
        "notes": notes,
    }


@router.get("/parse")
async def parse_query(
    q: str = Query(..., max_length=500, description="Query to parse, e.g., 'iPhone 15 vs S24'"),
    _admin: bool = Depends(verify_admin_key),
):
    """
    Debug endpoint: Parse a query without running full comparison.
    
    Returns extracted product information.
    """
    from app.services.extraction_service import parse_product_query

    # UNFLAGGED defect repair (same class as the `/url/compare` unpack and the
    # issue-#55 flush repair): `parse_product_query` returns `(parsed, usage)`
    # on every path -- its `-> Dict[str, Any]` annotation was wrong and is
    # corrected in the same change. Returning the value whole serialised the
    # 2-tuple as `"parsed"` AND leaked the token-usage object to the client.
    # Strict unpack, not a tolerant one: no mock of this function feeds this
    # route with a bare dict (checked), and a tolerant unpack would keep a
    # future wrong-shaped double alive. `flush_product_cache`'s tolerant unpack
    # is a DIFFERENT owner's decision and is deliberately left exactly as it is.
    result, _usage = await parse_product_query(q)
    return {
        "query": q,
        "parsed": result
    }

