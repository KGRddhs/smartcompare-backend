"""
Database Service - Supabase integration for storing comparisons and user data.

Two client paths:
  - get_user_supabase_client(access_token): anon key + user JWT -> RLS enforced
  - get_admin_supabase_client(): service-role key -> bypasses RLS (admin only)

W0-2 (LS-REQUEST-PATH-BLOCKING-02 / -04, CR-PERFORMANCE-03) --
ENABLE_SUPABASE_CLIENT_REUSE: this module also owns the ONE shared
`httpx.Client` every Supabase client is built on when that flag is ON. See
`build_supabase_client_options` for the design and its two deliberate
consequences.
"""
import hmac
import logging
import os
import threading
from typing import Dict, List, Optional
from datetime import datetime, timezone

import httpx
from supabase import create_client, Client, ClientOptions

from app.utils.db_offload import run_db  # M13-05 ENABLE_SYNC_DB_OFFLOAD
from app.utils.db_guard import note_if_guard_refusal  # INC-T1c: a guard refusal made visible
# S81-SF1 (R-SF1-9): log_search reads the per-compare request id of the S81-05 leaf.
from app.utils import request_context as _request_context

logger = logging.getLogger(__name__)


def _feedback_v2_enabled() -> bool:
    """S81-SF1 (R-SF1-18): `ENABLE_FEEDBACK_V2`, the SAME name as
    feedback_service.feedback_v2_enabled (which imports this module, so this local
    one-liner avoids the cycle; parity pinned by the RED file's r02). Read PER CALL."""
    return os.getenv("ENABLE_FEEDBACK_V2", "false").strip().lower() in (
        "true", "1", "yes", "on",
    )


def postgrest_error_code(exc: BaseException) -> Optional[str]:
    """S81-SF1 (R-SF1-27): the short PostgREST / SQLSTATE code of a failed write (for
    example 23502), for a constants-only log line; None when absent or not a short
    alphanumeric code. Never the message, details or hint (they carry the failing row)."""
    code = getattr(exc, "code", None)
    if isinstance(code, int) and not isinstance(code, bool):
        code = str(code)
    if isinstance(code, str) and 0 < len(code) <= 16 and code.isascii() and code.isalnum():
        return code
    return None

# Initialize Supabase credentials
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY")
SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_KEY")

# Admin client singleton (for health check, admin analytics, anonymous inserts)
_admin_client: Optional[Client] = None
# W0-2/S2: which flag state `_admin_client` was BUILT under (None = not built
# yet). Without it the `if _admin_client is None` memo check short-circuits the
# flag check, so flipping ENABLE_SUPABASE_CLIENT_REUSE OFF in Railway would keep
# serving the bounded, shared-transport client until a restart -- i.e. the flag
# would not be a real kill-switch for this module (it already is for
# `auth_service.get_admin_client`, which would leave the two admin clients on
# DIFFERENT timeouts after a rollback).
_admin_client_reuse: Optional[bool] = None

# --- W0-2: ENABLE_SUPABASE_CLIENT_REUSE shared transport -------------------
# The ONE process-wide httpx.Client every Supabase client is built on when the
# flag is ON, plus the lock guarding it and the memoised admin client.
_SHARED_HTTPX: Optional[httpx.Client] = None
# W0-2/S1: set once if the transport build ever raises, so the WARNING is logged
# once per process instead of once per request.
_SHARED_HTTPX_FAILED = False
# Two locks, never one: the admin-client build happens INSIDE `_CLIENT_LOCK`
# and itself needs the transport, so a single non-reentrant lock deadlocks.
# Ordering is always _CLIENT_LOCK -> _TRANSPORT_LOCK, never the reverse.
_CLIENT_LOCK = threading.Lock()
_TRANSPORT_LOCK = threading.Lock()

SUPABASE_CLIENT_REUSE_FLAG = "ENABLE_SUPABASE_CLIENT_REUSE"
SUPABASE_POSTGREST_TIMEOUT_ENV = "SUPABASE_POSTGREST_TIMEOUT_SECONDS"
_DEFAULT_POSTGREST_TIMEOUT_SECONDS = 8.0
_SHARED_CONNECT_TIMEOUT_SECONDS = 3.0

# Canonical change_source enum for user_preference_history (Migration 029).
# MUST stay in sync with the 029 CHECK constraint — drift is guarded by
# tests/test_preference_history_wiring.py::test_valid_change_sources_match_migration_029_enum.
VALID_PREFERENCE_CHANGE_SOURCES = frozenset({
    "manual_edit",
    "cohort_default",
    "onboarding_initial",
    "import_from_demographics",
    "system_correction",
})


def supabase_client_reuse_enabled() -> bool:
    """W0-2 -- ENABLE_SUPABASE_CLIENT_REUSE, read PER CALL via os.getenv (the
    price_service.exact_gate_enabled idiom) so Railway flips it without a
    restart. Default OFF."""
    return os.getenv(SUPABASE_CLIENT_REUSE_FLAG, "").strip().lower() in (
        "true", "1", "yes", "on",
    )


def shared_postgrest_timeout_seconds() -> float:
    """Seconds for SUPABASE_POSTGREST_TIMEOUT_SECONDS (default 8). A garbage
    value degrades to the default rather than crashing a request path."""
    raw = os.getenv(SUPABASE_POSTGREST_TIMEOUT_ENV, "").strip()
    if not raw:
        return _DEFAULT_POSTGREST_TIMEOUT_SECONDS
    try:
        value = float(raw)
    except (TypeError, ValueError):
        logger.warning(
            "[supabase] ignoring non-numeric %s=%r; using %ss",
            SUPABASE_POSTGREST_TIMEOUT_ENV, raw, _DEFAULT_POSTGREST_TIMEOUT_SECONDS,
        )
        return _DEFAULT_POSTGREST_TIMEOUT_SECONDS
    if value <= 0:
        logger.warning(
            "[supabase] ignoring non-positive %s=%r; using %ss",
            SUPABASE_POSTGREST_TIMEOUT_ENV, raw, _DEFAULT_POSTGREST_TIMEOUT_SECONDS,
        )
        return _DEFAULT_POSTGREST_TIMEOUT_SECONDS
    return value


def get_shared_httpx_client() -> Optional[httpx.Client]:
    """W0-2 -- the ONE httpx.Client shared by every Supabase client under
    ENABLE_SUPABASE_CLIENT_REUSE. Built lazily under `_TRANSPORT_LOCK`.

    ~100% of a `create_client` call is httpx's default TLS setup (a fresh
    SSLContext + certifi CA bundle load): ~215 ms on the dev box, ~450 ms for a
    user-scoped client that also touches `.postgrest`, all of it blocking CPU ON
    the event loop. Sharing one transport takes that to ~0.06 ms and keeps one
    keep-alive connection pool for the whole process.

    The timeout is read WHEN THE TRANSPORT IS BUILT, i.e. once per process --
    unlike the flag, a change to SUPABASE_POSTGREST_TIMEOUT_SECONDS needs a
    restart/redeploy to take effect.

    NEVER close this client: closing it would kill the transport for every
    Supabase client in the process.

    HTTP/1.1 ONLY (W0-2b, `http2=False`): a keep-alive POOL, one request per
    connection. On one shared HTTP/2 connection httpcore 1.0.9 couples every
    in-flight Supabase call: a hung PostgREST stream's read timeout tears the
    connection down and fails every unrelated request multiplexed on it, and
    the read timeout is per socket read, not per call. It also allocates h2
    stream ids outside its write lock (`_sync/http2.py:134` vs `:144`), so
    concurrent requests send out-of-order stream ids and the server kills the
    connection: ~4% of concurrent requests failed with NO hung call, 0 of
    3,989 with `http2=False` (measured on loopback TLS+ALPN, R-W0 red phase).
    The CR-PERFORMANCE-03 win is the shared SSLContext/certifi setup, which
    HTTP/1.1 keeps. `max_connections` stays >= the run_db executor width (40).

    FAILS OPEN (S1). Every flag-ON construction site reaches
    this function, and those sites cannot fail this way today, so any exception
    is swallowed: log ONCE at WARNING (module latch) and return None. The
    callers then build today's bare `create_client(url, key)`, degrading to
    today's transport rather than raising into the request path -- the same
    contract W0-3 mandates for the analogous case. The build is retried on the
    next call (it fails fast) so a transient failure can still recover, but only
    the first one is logged.
    """
    global _SHARED_HTTPX, _SHARED_HTTPX_FAILED
    if _SHARED_HTTPX is None:
        with _TRANSPORT_LOCK:
            if _SHARED_HTTPX is None:
                timeout = shared_postgrest_timeout_seconds()
                try:
                    _SHARED_HTTPX = httpx.Client(
                        timeout=httpx.Timeout(
                            timeout, connect=_SHARED_CONNECT_TIMEOUT_SECONDS
                        ),
                        http2=False,  # W0-2b: HTTP/1.1 pool, see docstring
                        follow_redirects=True,
                        limits=httpx.Limits(
                            max_connections=100, max_keepalive_connections=20
                        ),
                    )
                except Exception:  # noqa: BLE001 - deliberate fail-open
                    if not _SHARED_HTTPX_FAILED:
                        _SHARED_HTTPX_FAILED = True
                        logger.warning(
                            "[supabase] shared httpx transport could not be built; "
                            "falling back to per-client transports (today's behaviour). "
                            "This is logged once per process.",
                            exc_info=True,
                        )
                    return None
                logger.info(
                    "[supabase] shared httpx transport built: read=%ss connect=%ss",
                    timeout, _SHARED_CONNECT_TIMEOUT_SECONDS,
                )
    return _SHARED_HTTPX


def build_supabase_client_options() -> Optional[ClientOptions]:
    """W0-2 -- a FRESH ClientOptions carrying the SHARED httpx client, or None
    if the shared transport could not be built (S1 fail-open; callers then use
    today's bare `create_client(url, key)`).

    Fresh per construction is load-bearing: `supabase/_sync/client.py:72` does
    `self.options = copy.copy(options)` -- a SHALLOW copy -- so a module-level
    options object would hand every client the SAME `options.storage`. With
    `persist_session=True` (the default) one user's sign-in Session is written
    into that shared storage and the next `Client.create()` reads it back and
    stamps that JWT into its own headers: a cross-user JWT bleed. Sharing the
    TRANSPORT is safe (postgrest/gotrue/storage adopt an injected client as-is
    and never write an Authorization header onto it -- every leg passes its
    headers per request); sharing the OPTIONS is not.

    Only `httpx_client=` is passed. `postgrest_client_timeout` /
    `storage_client_timeout` are inert once a shared client is adopted (the
    library skips the `timeout=` forward on that branch) and emit a
    DeprecationWarning on the pinned 2.31.0, so the bound lives on the shared
    client itself.

    Two deliberate, test-pinned consequences of ONE shared transport:
      * the gotrue leg moves off httpx's 5.0 s default onto this knob's value
        (8 s by default) -- a LOOSENING of the auth ceiling;
      * `/home/savings`' legacy unbounded scan inherits the same bound (no
        per-route override; #116 / migration 036 is the real fix). Canary-watch.
    """
    shared = get_shared_httpx_client()
    if shared is None:
        return None
    return ClientOptions(httpx_client=shared)


def _reset_client_cache_for_tests() -> None:
    """Drop the memoised admin client (and its flag provenance) AND the shared
    transport + its fail-open latch. Test-only hook (W0-2); never called from
    production code. The shared client is deliberately NOT closed -- see
    get_shared_httpx_client."""
    global _admin_client, _admin_client_reuse, _SHARED_HTTPX, _SHARED_HTTPX_FAILED
    with _CLIENT_LOCK:
        _admin_client = None
        _admin_client_reuse = None
    with _TRANSPORT_LOCK:
        _SHARED_HTTPX = None
        _SHARED_HTTPX_FAILED = False


def _construct_admin_client(reuse: bool) -> Client:
    """Build ONE service-role client. `reuse=False` is the literal base
    expression (bare positional `create_client`, no `options=`), which is also
    the S1 fail-open fallback when the shared transport is unavailable."""
    if not SUPABASE_URL or not SUPABASE_SERVICE_KEY:
        raise ValueError("SUPABASE_URL and SUPABASE_SERVICE_KEY must be set")
    if reuse:
        options = build_supabase_client_options()
        if options is not None:
            return create_client(
                SUPABASE_URL, SUPABASE_SERVICE_KEY, options=options
            )
    return create_client(SUPABASE_URL, SUPABASE_SERVICE_KEY)


def get_admin_supabase_client() -> Client:
    """Get Supabase client with service-role key. ONLY for admin operations.

    W0-2: memoised as it already was, but the memo now records WHICH flag state
    it was built under, so flipping ENABLE_SUPABASE_CLIENT_REUSE at runtime
    rebuilds instead of serving the old client until a restart (S2). Flag OFF
    from process start is unchanged: first call builds with the bare
    `create_client`, every later call returns that singleton.
    """
    global _admin_client, _admin_client_reuse
    reuse = supabase_client_reuse_enabled()
    if _admin_client is None:
        if reuse:
            # W0-2: double-checked under the lock so concurrent run_db threads
            # build exactly one admin client, on the shared transport.
            with _CLIENT_LOCK:
                if _admin_client is None:
                    _admin_client = _construct_admin_client(True)
                    _admin_client_reuse = True
        else:
            # Base branch, deliberately lock-free: today's benign race (two
            # threads can both build) is left exactly as it is when the flag
            # is OFF.
            _admin_client = _construct_admin_client(False)
            _admin_client_reuse = False
    elif _admin_client_reuse is not None and _admin_client_reuse != reuse:
        # The flag flipped since this client was built. The Railway rollback
        # direction is the one that matters: it must restore the 120 s timeout
        # rather than keep serving the 8 s-bounded client until a restart.
        with _CLIENT_LOCK:
            if _admin_client_reuse != reuse:
                _admin_client = _construct_admin_client(reuse)
                _admin_client_reuse = reuse
    return _admin_client


def get_user_supabase_client(access_token: str) -> Client:
    """Get Supabase client with anon key + user JWT. RLS is enforced.

    W0-2: still ONE client per request under the flag -- the JWT belongs on the
    per-request postgrest client's own header bag, never on a shared object --
    but it is built on the shared transport, so it costs ~0.06 ms instead of
    ~450 ms of TLS setup on the event loop.
    """
    if not SUPABASE_URL or not SUPABASE_ANON_KEY:
        raise ValueError("SUPABASE_URL and SUPABASE_ANON_KEY must be set")
    options = (
        build_supabase_client_options() if supabase_client_reuse_enabled() else None
    )
    if options is not None:
        client = create_client(SUPABASE_URL, SUPABASE_ANON_KEY, options=options)
    else:
        client = create_client(SUPABASE_URL, SUPABASE_ANON_KEY)
    client.postgrest.auth(access_token)
    return client


# Backward compat alias -- routes that haven't been migrated yet
def get_supabase_client() -> Client:
    """DEPRECATED: Use get_admin_supabase_client() or get_user_supabase_client(token).
    Returns admin client for backward compatibility."""
    return get_admin_supabase_client()


def _validate_renderable(payload: dict) -> bool:
    """Return True iff payload has the minimum keys ResultsScreen needs.

    Used by save_comparison() to gate which rows reach the history table —
    only renderable rows are persisted. See Bundle A design §5.2.
    """
    if not isinstance(payload, dict):
        return False
    products = (
        payload.get("overview", {}).get("products")
        or payload.get("products")
        or []
    )
    if len(products) < 2:
        return False
    if not all(isinstance(p, dict) and p.get("name") for p in products[:2]):
        return False
    query = payload.get("metadata", {}).get("query")
    return bool(query)


# ============================================
# User Functions
# ============================================

async def get_user_by_id(user_id: str) -> Optional[Dict]:
    """Get user by ID"""
    try:
        client = get_supabase_client()
        response = await run_db(
            lambda: client.table("users").select("*").eq("id", user_id).single().execute()
        )
        return response.data
    except Exception as e:
        logger.error(f"Error getting user: {e}")
        return None


async def get_user_by_email(email: str) -> Optional[Dict]:
    """Get user by email"""
    try:
        client = get_supabase_client()
        response = client.table("users").select("*").eq("email", email).single().execute()
        return response.data
    except Exception as e:
        logger.error(f"Error getting user by email: {e}")
        return None


async def create_user(email: str, subscription_tier: str = "free") -> Optional[Dict]:
    """Create a new user"""
    try:
        client = get_supabase_client()
        response = client.table("users").insert({
            "email": email,
            "subscription_tier": subscription_tier
        }).execute()
        return response.data[0] if response.data else None
    except Exception as e:
        note_if_guard_refusal(e, "database_service.create_user")
        logger.error(f"Error creating user: {e}")
        return None


async def update_user_subscription(
    user_id: str, 
    tier: str, 
    expires_at: Optional[datetime] = None
) -> bool:
    """Update user's subscription tier"""
    try:
        client = get_supabase_client()
        update_data = {
            "subscription_tier": tier,
            "updated_at": datetime.now(timezone.utc).isoformat()
        }
        if expires_at:
            update_data["subscription_expires_at"] = expires_at.isoformat()
        
        client.table("users").update(update_data).eq("id", user_id).execute()
        return True
    except Exception as e:
        note_if_guard_refusal(e, "database_service.update_subscription")
        logger.error(f"Error updating subscription: {e}")
        return False


# ============================================
# Account Deletion
# ============================================

async def delete_user_data_cascade(user_id: str) -> bool:
    """Delete all user data atomically via Postgres function. Returns True on success."""
    client = get_admin_supabase_client()
    try:
        client.rpc("delete_user_cascade", {"target_user_id": user_id}).execute()
        return True
    except Exception as e:
        note_if_guard_refusal(e, "database_service.delete_user_cascade")
        # U8b: never format the exception. A PostgREST APIError's str() carries
        # `details`, which for a constraint violation is "Failing row contains
        # (...)" -- the user's whole row (email, name, demographics).
        logger.error(
            "Error in cascade delete for user %s: %s (sqlstate=%s)",
            user_id, type(e).__name__, getattr(e, "code", None),
        )
        raise


# ============================================
# Comparison Functions
# ============================================

async def save_comparison(
    full_response: Dict,
    query: str,
    input_type: str = "text",
    user_id: Optional[str] = None,
) -> Optional[Dict]:
    """
    Save a comparison to the database.

    Args:
        full_response: The entire API response dict (products, comparison, metadata, etc.)
        query: Original search query
        input_type: "text" or "camera"
        user_id: Authenticated user's ID, or None for anonymous

    Returns:
        Saved comparison record or None on failure
    """
    if not _validate_renderable(full_response):
        logger.warning(
            "save_comparison: skipping unrenderable payload "
            f"(user_id={user_id}, comparison_renderable=false)"
        )
        # Sentry breadcrumb tag (no-op if Sentry not configured)
        try:
            import sentry_sdk
            sentry_sdk.set_tag("comparison_renderable", "false")
            sentry_sdk.add_breadcrumb(
                category="comparison.save",
                message="skipped unrenderable payload",
                level="warning",
            )
        except Exception:
            pass
        return None

    try:
        client = get_supabase_client()

        products = (
            full_response.get("overview", {}).get("products")
            or full_response.get("products")
            or []
        )
        product_names = [p["name"] for p in products[:2]]

        record = {
            "full_response": full_response,
            "query": query,
            "input_type": input_type,
            "product_names": product_names,
            "schema_version": 2,
        }

        if user_id:
            record["user_id"] = user_id

        response = await run_db(lambda: client.table("comparisons").insert(record).execute())
        return response.data[0] if response.data else None
    except Exception as e:
        # Fire-and-forget — never break the comparison response
        # LOG-RED-2: the type, the code and the line only; the message can hold the row.
        logger.warning("Error saving comparison: type=%s code=%s line=%d", type(e).__name__,
                       postgrest_error_code(e), e.__traceback__.tb_lineno)
        return None


async def get_user_comparisons(
    user_id: str,
    limit: int = 20,
    offset: int = 0,
    search: Optional[str] = None,
    access_token: Optional[str] = None,
) -> List[Dict]:
    """Get user's comparison history, optionally filtered by product name search.

    Only schema_version=2 rows are returned. Legacy v1 rows are hidden from
    the history list because they cannot be safely rendered by ResultsScreen.
    See Bundle A design §5.2.
    """
    try:
        client = get_user_supabase_client(access_token) if access_token else get_admin_supabase_client()
        query = (
            client.table("comparisons")
            .select("*")
            .eq("user_id", user_id)
            .eq("schema_version", 2)
            .order("created_at", desc=True)
        )

        if search:
            escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            query = query.ilike("query", f"%{escaped}%")

        response = await run_db(lambda: query.range(offset, offset + limit - 1).execute())
        return response.data or []
    except Exception as e:
        logger.error(f"Error getting comparisons: {e}")
        return []


async def get_comparison_by_id(
    comparison_id: str,
    access_token: Optional[str] = None,
    include_legacy: bool = False,
) -> Optional[Dict]:
    """Get a specific comparison by ID.

    By default v1 rows are hidden (return None) — they cannot be rendered by
    ResultsScreen. Pass include_legacy=True when the caller needs to operate
    on v1 rows regardless (e.g. the DELETE handler which lets users clean up
    stale history). See Bundle A design §5.2.
    """
    try:
        client = get_user_supabase_client(access_token) if access_token else get_admin_supabase_client()
        response = (
            client.table("comparisons")
            .select("*")
            .eq("id", comparison_id)
            .single()
            .execute()
        )
        row = response.data
        if row and not include_legacy and row.get("schema_version", 1) < 2:
            return None
        return row
    except Exception as e:
        logger.error(f"Error getting comparison: {e}")
        return None


async def delete_comparison(comparison_id: str, user_id: str, access_token: Optional[str] = None) -> bool:
    """Delete a comparison (only if owned by user)."""
    try:
        client = get_user_supabase_client(access_token) if access_token else get_admin_supabase_client()
        response = (
            client.table("comparisons")
            .delete()
            .eq("id", comparison_id)
            .eq("user_id", user_id)
            .execute()
        )
        return len(response.data) > 0 if response.data else False
    except Exception as e:
        logger.error(f"Error deleting comparison: {e}")
        return False


class ShareTokenError(Exception):
    """Raised when share-token persistence fails for a non-recoverable reason
    (schema drift, RLS denial, transient DB outage). The route layer can
    distinguish this from "comparison not found" (None return) and surface a
    500 with a meaningful error code instead of a misleading 404.

    Per Session 42 post-mortem on the share_token varchar(12) drift: the
    silent-failure pattern (broad try/except returning None) hid a real bug
    for ~6 sessions. Future schema-vs-code drift should fail LOUD: log at
    ERROR with the underlying cause, then propagate as ShareTokenError so
    callers can decide whether to 500 or degrade gracefully.
    """


async def create_share_token(comparison_id: str, user_id: str) -> Optional[str]:
    """
    Generate a share token for a comparison.
    Verifies ownership. Returns existing token if already shared.
    Retries on collision (max 3 attempts).

    Returns None ONLY when the comparison does not exist (legitimate 404
    case). Raises ``PermissionError`` when the caller doesn't own the
    comparison (mapped to 403 by the route layer). Raises
    ``ShareTokenError`` on any persistence failure — schema drift, RLS
    denial, transient DB outage, etc. — so the route layer can return a
    proper 500 with cause information instead of a misleading 404.
    """
    import secrets

    # INC-SEC-1 C1: always the server client. The share route passes no token, so the
    # user branch was dead in production, and 055 removes the app-role UPDATE on
    # comparisons; the ownership check below stays the control.
    client = get_admin_supabase_client()

    # Fetch comparison and verify ownership. Lookup failures here mean
    # the row genuinely doesn't exist (or RLS hides it) — return None so
    # the route maps to 404. Don't swallow other exceptions.
    try:
        comparison = await get_comparison_by_id(comparison_id)
    except Exception as exc:
        logger.error(
            "Share-token lookup failed for comparison=%s: %s",
            comparison_id, exc, exc_info=True,
        )
        raise ShareTokenError(f"Comparison lookup failed: {exc}") from exc
    if not comparison:
        return None
    if comparison.get("user_id") != user_id:
        raise PermissionError("Not authorized to share this comparison")

    # Return existing token if already shared (idempotent).
    existing_token = comparison.get("share_token")
    if existing_token:
        return existing_token

    # Generate and store token (retry on collision).
    last_exc: Optional[Exception] = None
    for attempt in range(3):
        token = secrets.token_urlsafe(16)  # ~22 chars, 128-bit entropy
        try:
            response = (
                client.table("comparisons")
                .update({"share_token": token})
                .eq("id", comparison_id)
                .eq("user_id", user_id)
                .execute()
            )
            if response.data:
                return token
            # No-rows-updated despite a successful execute() means an RLS
            # filter ate the update silently. Surface that as an error
            # rather than retrying or returning None.
            last_exc = ShareTokenError(
                f"Share-token update affected 0 rows (RLS or stale ownership) "
                f"for comparison={comparison_id}, attempt={attempt+1}"
            )
            break
        except Exception as exc:
            err_str = str(exc).lower()
            if "unique" in err_str and attempt < 2:
                continue  # Retry with a new token
            # Anything else (schema drift, network, RLS) is non-recoverable.
            logger.error(
                "Share-token write failed for comparison=%s (attempt %d/3): %s",
                comparison_id, attempt + 1, exc, exc_info=True,
            )
            last_exc = exc
            break

    if last_exc is not None:
        if isinstance(last_exc, ShareTokenError):
            raise last_exc
        raise ShareTokenError(f"Share-token write failed: {last_exc}") from last_exc
    # All 3 attempts collided on unique violation.
    raise ShareTokenError(
        f"Failed to mint a unique share token after 3 collisions for comparison={comparison_id}"
    )


async def get_shared_comparison(share_token: str) -> Optional[Dict]:
    """
    Get a shared comparison by share token. No auth required.
    Strips personalization fields from full_response.
    """
    try:
        client = get_admin_supabase_client()
        response = (
            client.table("comparisons")
            .select("id, query, product_names, input_type, full_response, created_at")
            .eq("share_token", share_token)
            .single()
            .execute()
        )
        if not response.data:
            return None

        data = response.data

        # Strip personalization fields from full_response
        full_response = data.get("full_response", {})
        if isinstance(full_response, dict):
            for key in ("personalized", "personalization_factors", "personalization_prompt"):
                full_response.pop(key, None)
            data["full_response"] = full_response

        return data
    except Exception as e:
        logger.warning(f"Error getting shared comparison: {e}", exc_info=True)
        return None


async def get_user_comparison_count(user_id: str, access_token: Optional[str] = None) -> int:
    """Get total number of renderable (schema_version=2) comparisons for a user.

    Excludes legacy v1 rows for parity with get_user_comparisons.
    """
    try:
        client = get_user_supabase_client(access_token) if access_token else get_admin_supabase_client()
        response = (
            client.table("comparisons")
            .select("id", count="exact")
            .eq("user_id", user_id)
            .eq("schema_version", 2)
            .execute()
        )
        return response.count or 0
    except Exception as e:
        logger.error(f"Error counting comparisons: {e}")
        return 0


# ============================================
# Search Logging Functions
# ============================================

def search_log_truth_enabled() -> bool:
    """W4-13 flag 1 (`ENABLE_SEARCH_LOG_TRUTH`, default OFF, read PER CALL).

    ON: search_logs rows record what happened -- failure rows carry the
    orchestrator's cost, a delivered partial is marked, the stream's
    success:False terminals / abandoned streams and /url/compare + /text/quick
    write rows. OFF: every call site passes exactly today's kwargs. Never
    changes a response, a status, metering or a refund. No precondition.
    """
    return os.getenv("ENABLE_SEARCH_LOG_TRUTH", "").strip().lower() in (
        "true", "1", "yes", "on",
    )


def search_log_synthetic_marker_enabled() -> bool:
    """W4-13 flag 2 (`ENABLE_SEARCH_LOG_SYNTHETIC_MARKER`, default OFF, read
    PER CALL). ON: `log_search` writes `is_synthetic` and the admin readers
    skip `is_synthetic IS TRUE` rows. HARD PRECONDITION: migration 042 APPLIED
    (the insert names the column; `log_search` swallows the failure)."""
    return os.getenv("ENABLE_SEARCH_LOG_SYNTHETIC_MARKER", "").strip().lower() in (
        "true", "1", "yes", "on",
    )


def _is_synthetic_request(request) -> bool:
    """True iff `SEARCH_LOG_SYNTHETIC_TOKEN` AND the `X-Qaren-Synthetic` header
    are BOTH non-empty and equal (ruling C2: `compare_digest(b'', b'')` is True,
    so the emptiness guards run BEFORE the compare). Bytes compare with
    surrogateescape, as `admin_routes.verify_admin_key` does: a `str` compare
    raises TypeError on a non-ASCII header. Deliberately no broad except
    (ruling C11) -- this path cannot raise. The token is never logged."""
    token = os.getenv("SEARCH_LOG_SYNTHETIC_TOKEN", "")
    headers = getattr(request, "headers", None)
    header = (headers.get("x-qaren-synthetic") if headers is not None else None) or ""
    if not token or not header:
        return False
    return hmac.compare_digest(
        header.encode("utf-8", errors="surrogateescape"),
        token.encode("utf-8", errors="surrogateescape"),
    )


async def log_search(
    query: str,
    input_type: str = "text",
    user_id: Optional[str] = None,
    products_found: Optional[List[str]] = None,
    success: bool = True,
    error_message: Optional[str] = None,
    cost: float = 0.0,
    duration_ms: int = 0,
    is_synthetic: Optional[bool] = None,
) -> None:
    """
    Log a search/comparison request for analytics. Fire-and-forget.

    Args:
        query: The search query
        input_type: "text" or "camera"
        user_id: Authenticated user ID or None
        products_found: List of product names identified
        success: Whether the comparison succeeded
        error_message: Error message if failed
        cost: Total API cost in USD
        duration_ms: Request duration in milliseconds
        is_synthetic: W4-13 caller classification; written ONLY when not None
            AND ENABLE_SEARCH_LOG_SYNTHETIC_MARKER is ON (042 applied)
    """
    try:
        client = get_supabase_client()
        record = {
            "query": query,
            "input_type": input_type,
            "products_found": products_found or [],
            "success": success,
            "cost": cost,
            "duration_ms": duration_ms,
        }
        if user_id:
            record["user_id"] = user_id
        if error_message:
            record["error_message"] = error_message
        if is_synthetic is not None and search_log_synthetic_marker_enabled():
            record["is_synthetic"] = bool(is_synthetic)
        # S81-SF1 (ENABLE_FEEDBACK_V2, read FIRST, so OFF reads no request state): the
        # bound per-compare request id, written only when bound (migration 049). No new
        # parameter: the id comes from the request ContextVars, which a task created on
        # the request path inherits.
        if _feedback_v2_enabled():
            compare_request_id = _request_context.compare_request_id()
            if compare_request_id is not None:
                record["compare_request_id"] = compare_request_id

        # #115 — fire-and-forget but still loop-stalling: this is one of the two
        # highest-frequency request-path writes. run_db offloads under
        # ENABLE_SYNC_DB_OFFLOAD; inline (byte-identical) when OFF.
        await run_db(lambda: client.table("search_logs").insert(record).execute())
    except Exception as e:
        # Never fail the request for logging. S81-SF1 (R-SF1-27, unflagged): constants
        # only (the exception text carries the failing row).
        logger.warning(
            "[SEARCH_LOG] insert failed type=%s code=%s",
            type(e).__name__, postgrest_error_code(e),
        )


# ============================================
# Product Dedup Functions
# ============================================

async def upsert_product(
    canonical_name: str,
    brand: Optional[str] = None,
    category: Optional[str] = None,
) -> Optional[str]:
    """
    Upsert a product by exact canonical_name. Returns product ID.
    Updates last_seen_at on existing records.
    """
    try:
        client = get_supabase_client()
        response = client.table("products").upsert(
            {
                "canonical_name": canonical_name,
                "brand": brand,
                "category": category,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
            on_conflict="canonical_name",
        ).execute()
        return response.data[0]["id"] if response.data else None
    except Exception as e:
        logger.error(f"Error upserting product: {e}")
        return None


async def upsert_products_from_comparison(full_response: Dict) -> List[str]:
    """
    Upsert all products from a comparison response. Returns list of product IDs.
    """
    product_ids = []
    for product in full_response.get("products", []):
        name = f"{product.get('brand', '')} {product.get('name', '')}".strip()
        if name:
            pid = await upsert_product(
                canonical_name=name,
                brand=product.get("brand"),
                category=product.get("category"),
            )
            if pid:
                product_ids.append(pid)
    return product_ids


# ============================================
# Health Check
# ============================================

async def health_check() -> Dict:
    """Check database connection health"""
    try:
        client = get_supabase_client()
        # Simple query to test connection
        client.table("users").select("id").limit(1).execute()
        return {"status": "healthy", "connection": "ok"}
    except Exception as e:
        return {"status": "unhealthy", "error": str(e)}


# ============================================
# Demographics + cohort match cache (migration 013)
# ============================================


async def save_user_demographics(user_id: str, profile: Dict) -> Dict:
    """Persist demographics_profile JSONB on the users row.

    `profile` is the full payload (raw demographics + submitted_at + cohort_match
    snapshot). Caller is responsible for shape; we just upsert the column.
    """
    try:
        admin = get_admin_supabase_client()
        admin.table("users").update({
            "demographics_profile": profile,
        }).eq("id", user_id).execute()
        return {"success": True}
    except Exception as e:
        note_if_guard_refusal(e, "database_service.save_demographics")
        logger.error(f"[DB] save_user_demographics failed for user {user_id}: {e}")
        return {"success": False, "error": "Failed to save demographics"}


async def get_user_demographics(user_id: str) -> Optional[Dict]:
    """Read demographics_profile JSONB. Returns None when absent or on error."""
    try:
        admin = get_admin_supabase_client()
        response = admin.table("users").select(
            "demographics_profile"
        ).eq("id", user_id).single().execute()
        if response.data:
            return response.data.get("demographics_profile")
        return None
    except Exception as e:
        logger.error(f"[DB] get_user_demographics failed for user {user_id}: {e}")
        return None


# ============================================
# Attribution source (migration 019)
# ============================================


async def save_user_attribution(user_id: str, source: str) -> Dict:
    """Persist attribution_source on the users row.

    Caller (POST /api/v1/auth/attribution) is responsible for enum validation
    via Pydantic. The DB CHECK constraint from migration 019 mirrors the
    enum as defense-in-depth.
    """
    try:
        admin = get_admin_supabase_client()
        admin.table("users").update({
            "attribution_source": source,
        }).eq("id", user_id).execute()
        return {"success": True}
    except Exception as e:
        note_if_guard_refusal(e, "database_service.save_attribution")
        logger.error(f"[DB] save_user_attribution failed for user {user_id}: {e}")
        return {"success": False, "error": "Failed to save attribution"}


async def record_preference_history(
    user_id: str,
    preferences: Optional[Dict],
    change_source: str,
) -> bool:
    """Append a snapshot of `users.preferences` to user_preference_history.

    Append-only audit log (Migration 029) the eval loop reads to correlate
    "preferences changed at T1 -> verdicts at T2 felt better/worse." Called
    fire-and-forget from save_user_preferences after a successful UPDATE, so
    this MUST fail soft: any error returns False and logs rather than raising
    into the (already-succeeded) preferences write.

    Service-role client by design — 029 has no anon/authenticated INSERT
    policy (tamper-resistant audit trail).

    `change_source` is validated against VALID_PREFERENCE_CHANGE_SOURCES
    before the DB round-trip so a typo'd source fails locally instead of
    burning a request on a guaranteed CHECK rejection.
    """
    if change_source not in VALID_PREFERENCE_CHANGE_SOURCES:
        logger.warning(
            "[DB] record_preference_history: invalid change_source %r for user %s "
            "(allowed: %s) — snapshot NOT written",
            change_source,
            user_id,
            sorted(VALID_PREFERENCE_CHANGE_SOURCES),
        )
        return False
    try:
        admin = get_admin_supabase_client()
        admin.table("user_preference_history").insert({
            "user_id": user_id,
            # 029 column is NOT NULL — coerce a None snapshot to '{}' rather
            # than send NULL (which the DB would reject).
            "preferences": preferences or {},
            "change_source": change_source,
            # created_at is DB-defaulted (now()); do not send a client clock.
        }).execute()
        return True
    except Exception as e:
        logger.warning(
            "[DB] record_preference_history failed for user %s (source=%s): %r",
            user_id,
            change_source,
            e,
        )
        return False
