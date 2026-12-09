"""INC-SH403: the live price path stops asking a host that refused it.

``ENABLE_HOST_STOP_AFTER_REFUSAL`` (default OFF, read PER CALL). OFF: every
helper here is one environment read and a return, so every request is as before.

ON: a refusal seen at one of the three Shopify request sites (the catalogue read,
its ``/meta.json``, the product-feed fetch) stops the WHOLE host. A refusal is
read from the status and the headers only, never from the body (FIX2): a 429 is
``throttled``; a 403 is ``refused`` (``challenge`` when it carries the header
``cf-mitigated: challenge``, name and value in any case, any part of a value the
client merged with commas: a label only); any other status is a stop only with
that header (``challenge``); a 503 is NEVER a stop, whatever its body or
headers. So a page holding a wall phrase, answered 200 or 404 without that
header, is no stop. The key ``host_stop:<host>`` (the host as
INC-SH1's ``_shopify_named_host_key`` gives it: lower case, one leading ``www.``
stripped; a subdomain and its apex are different hosts) holds the deadline
(epoch seconds, ``time.time()``) with that lifetime, and a process memory holds
the same deadline. ``admit`` is False while the memory's deadline or the key
lives; those three sites and the two generic page fetchers then skip the host,
and the product-feed fetch asks again after its per-domain wait, the last thing
before its request. Nothing here retries, uses another address, or changes how
the client looks.

THE LIMITS: a redirect the HTTP library follows itself is not checked (a refusal
behind it stops the host that was ASKED, not the one that refused), and a
request already in flight when the first refusal lands is not recalled (one
answer per request in flight; a request already handed to the thread pool is in
flight).

THE LIFETIME: ``HOST_STOP_HOURS`` hours; unset, garbage, zero, negative, not
finite or above 168 (one week) mean 24; never under 60 seconds (a zero lifetime
would write a key without expiry).

THE CACHE: the module's own calls through ``run_redis_offloop_pool`` (always the
pool; the write durable). A cache fault never raises and never stops a host this
process has not seen refuse (fail open); a host it has seen stays stopped by the
memory until its deadline. ``admit`` copies a deadline it reads from the key into
the memory, and reads the memory again after that key read.

THE SKIP LINE: at most once per comparison and host (the scope bound by
``bind_scope`` in ``_init_provider_attempts``); outside a comparison once per
process, host and clock hour.

A leaf: the standard library plus the cache and off-loop helpers; no other app
module is imported.
"""
from __future__ import annotations

import contextvars
import logging
import math
import os
import threading
import time
from typing import Any, Dict, Optional, Set, Tuple
from urllib.parse import urlparse

from app.services import cache_service
from app.utils.redis_offloop import run_redis_offloop_pool

logger = logging.getLogger(__name__)

SWITCH = "ENABLE_HOST_STOP_AFTER_REFUSAL"
HOURS_KNOB = "HOST_STOP_HOURS"
KEY_PREFIX = "host_stop:"
DEFAULT_HOURS = 24.0
MAX_HOURS = 168.0
MIN_SECONDS = 60
_UNBOUND_SKIP_CAP = 4096

_MEMORY: Dict[str, float] = {}
_MEMORY_LOCK = threading.Lock()
_UNBOUND_SKIPS: Set[Tuple[str, int]] = set()

_skip_scope: "contextvars.ContextVar[Optional[set]]" = contextvars.ContextVar(
    "host_stop_skip_scope", default=None,
)


def stop_enabled() -> bool:
    """True iff ``ENABLE_HOST_STOP_AFTER_REFUSAL`` is truthy. Read PER CALL."""
    return os.getenv(SWITCH, "false").strip().lower() in ("true", "1", "yes", "on")


def stop_hours() -> float:
    """``HOST_STOP_HOURS`` as hours; unset, garbage, zero, negative, not finite or
    above ``MAX_HOURS`` (one week): 24 (FIX2: the cap; the stopped line prints it)."""
    raw = os.getenv(HOURS_KNOB, "")
    try:
        hours = float(str(raw).strip())
    except (TypeError, ValueError):
        return DEFAULT_HOURS
    if not math.isfinite(hours) or hours <= 0 or hours > MAX_HOURS:
        return DEFAULT_HOURS
    return hours


def lifetime_seconds(hours: float) -> int:
    """The key's lifetime in seconds: never under ``MIN_SECONDS``."""
    try:
        seconds = int(round(float(hours) * 3600))
    except (TypeError, ValueError, OverflowError):
        seconds = int(DEFAULT_HOURS * 3600)
    return max(MIN_SECONDS, seconds)


def _hours_text(hours: float) -> str:
    return str(int(hours)) if float(hours).is_integer() else ("%g" % hours)


def host_key(host_or_url: Any) -> str:
    """The host, lower case, one leading www. stripped; empty when none (the rule
    of price_service._shopify_named_host_key; a bare host is read as a host)."""
    if not isinstance(host_or_url, str):
        return ""
    text = host_or_url.strip()
    if not text:
        return ""
    if "://" not in text:
        text = "//" + text
    try:
        host = (urlparse(text).hostname or "").strip().lower()
    except Exception:  # noqa: BLE001 - a malformed value has no host
        return ""
    return host[4:] if host.startswith("www.") else host


def bind_scope() -> None:
    """Bind a fresh per-comparison set of skipped hosts (switch ON only)."""
    if not stop_enabled():
        return
    _skip_scope.set(set())


def _challenge_header(headers: Any) -> bool:
    """True iff ``headers`` carry ``cf-mitigated: challenge`` (name and value in
    any case; a merged value such as "challenge, challenge" counts when any of its
    comma-separated parts is "challenge"). An odd header object reads as absent;
    never raises."""
    try:
        items = headers.items() if hasattr(headers, "items") else []
        for name, value in items:
            if str(name).strip().lower() != "cf-mitigated":
                continue
            if any(part.strip().lower() == "challenge" for part in str(value).split(",")):
                return True
    except Exception:  # noqa: BLE001 - an odd header object reads as absent
        return False
    return False


def _refusal_reason(status: Any, headers: Any) -> Optional[str]:
    """The refusal an answer is, from its status and headers only (FIX2; the body
    is never read): a 503 never; a 429 ``throttled``; a 403 ``refused`` (or
    ``challenge`` with the header); any other status ``challenge`` only with the
    header; else None."""
    if status == 503:
        return None  # a 503 is never a stop, whatever its body or headers
    if status == 429:
        return "throttled"
    challenge = _challenge_header(headers)
    if status == 403:
        return "challenge" if challenge else "refused"
    return "challenge" if challenge else None


def _memory_deadline(host: str, now: float) -> Optional[float]:
    with _MEMORY_LOCK:
        deadline = _MEMORY.get(host)
        if deadline is None:
            return None
        if deadline <= now:
            _MEMORY.pop(host, None)
            return None
        return deadline


def _remember(host: str, deadline: float) -> None:
    with _MEMORY_LOCK:
        old = _MEMORY.get(host)
        _MEMORY[host] = deadline if old is None else max(old, deadline)


def _read_key(host: str) -> Any:
    return cache_service.get_cached(KEY_PREFIX + host)


def _write_key(host: str, deadline: float, seconds: int) -> Any:
    return cache_service.set_cached(KEY_PREFIX + host, deadline, seconds)


def _as_deadline(value: Any) -> Optional[float]:
    if isinstance(value, bool) or value is None:
        return None
    try:
        deadline = float(value)
    except (TypeError, ValueError):
        return None
    return deadline if math.isfinite(deadline) else None


def _log_skip(host: str, now: float) -> None:
    scope = _skip_scope.get()
    if isinstance(scope, set):
        if host in scope:
            return
        scope.add(host)
    else:
        mark = (host, int(now // 3600))
        with _MEMORY_LOCK:
            if mark in _UNBOUND_SKIPS:
                return
            if len(_UNBOUND_SKIPS) >= _UNBOUND_SKIP_CAP:
                _UNBOUND_SKIPS.clear()
            _UNBOUND_SKIPS.add(mark)
    logger.info("[HOST_STOP] skip host=%s", host)


async def observe(host_or_url: Any, status: Any, headers: Any = None, body: Any = None) -> None:
    """Write the stop of the host when the answer is a refusal. Never raises.
    ``body`` is accepted and ignored (FIX2: a refusal is read from the status and
    the headers only)."""
    if not stop_enabled():
        return
    try:
        reason = _refusal_reason(status, headers)
        if reason is None:
            return
        host = host_key(host_or_url)
        if not host:
            return
        now = time.time()
        if _memory_deadline(host, now) is not None:
            return  # already stopped by this process
        hours = stop_hours()
        seconds = lifetime_seconds(hours)
        deadline = now + seconds
        _remember(host, deadline)
        logger.info(
            "[HOST_STOP] stopped host=%s reason=%s status=%s hours=%s",
            host, reason, status, _hours_text(hours),
        )
        try:
            await run_redis_offloop_pool(_write_key, host, deadline, seconds, durable=True)
        except Exception:  # noqa: BLE001 - the memory still holds the stop
            return
    except Exception:  # noqa: BLE001 - observation never breaks a fetch
        return


async def observe_response(url: Any, resp: Any) -> None:
    """``observe`` over a response object: its status and headers only, never its
    body (FIX2); with the switch OFF nothing of the response is read."""
    if not stop_enabled():
        return
    try:
        status = getattr(resp, "status_code", None)
        headers = getattr(resp, "headers", None)
    except Exception:  # noqa: BLE001 - an odd response is no refusal
        return
    await observe(url, status, headers)


async def admit(host_or_url: Any) -> bool:
    """True = a request to this host may be sent. Never raises; fails open."""
    if not stop_enabled():
        return True
    try:
        host = host_key(host_or_url)
        if not host:
            return True
        now = time.time()
        deadline = _memory_deadline(host, now)
        if deadline is None:
            try:
                raw = await run_redis_offloop_pool(_read_key, host)
            except Exception:  # noqa: BLE001 - the cache down: fail open
                raw = None
            found = _as_deadline(raw)
            if found is None or found <= now:
                # FIX2: the memory again after the key read (the pool can queue the
                # read): a refusal this process saw meanwhile still stops the request.
                if _memory_deadline(host, time.time()) is None:
                    return True
            else:
                _remember(host, found)
        _log_skip(host, now)
        return False
    except Exception:  # noqa: BLE001 - fail open
        return True
