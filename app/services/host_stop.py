"""INC-SH403: the live price path stops asking a host that refused it.

``ENABLE_HOST_STOP_AFTER_REFUSAL`` (default OFF, read PER CALL). OFF: every
helper here is one environment read and a return, so every request is as before.

ON: a 403, a 429 or a challenge page (INC-SH1's classifier
``price_service.shopify_named_read_refusal``, unchanged; its 503 "throttled" is
taken out here: a 503 is NOT a stop) seen at one of the three Shopify request
sites (the catalogue read, its ``/meta.json``, the product-feed fetch) stops the
WHOLE host: the key ``host_stop:<host>`` (the host as INC-SH1's
``_shopify_named_host_key`` gives it: lower case, one leading ``www.`` stripped;
a subdomain and its apex are different hosts) holds the deadline (epoch seconds,
``time.time()``) with that lifetime, and a process memory holds the same
deadline. ``admit`` is False while the memory's deadline or the key lives; those
three sites and the two generic page fetchers then send NO request. Nothing here
retries, uses another address, or changes how the client looks.

THE LIFETIME: ``HOST_STOP_HOURS`` hours (any positive number); unset, garbage,
zero or negative mean 24; never under 60 seconds (a zero lifetime would write a
key without expiry).

THE CACHE: the module's own calls through ``run_redis_offloop_pool`` (always the
pool; the write durable). A cache fault never raises and never stops a host this
process has not seen refuse (fail open); a host it has seen stays stopped by the
memory until its deadline. ``admit`` copies a deadline it reads from the key into
the memory.

THE SKIP LINE: at most once per comparison and host (the scope bound by
``bind_scope`` in ``_init_provider_attempts``); outside a comparison once per
process, host and clock hour.

A leaf: standard library plus the cache and off-loop helpers; price_service is
imported inside a function only.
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
    """``HOST_STOP_HOURS`` as hours; unset, garbage, zero, negative or not finite: 24."""
    raw = os.getenv(HOURS_KNOB, "")
    try:
        hours = float(str(raw).strip())
    except (TypeError, ValueError):
        return DEFAULT_HOURS
    if not math.isfinite(hours) or hours <= 0:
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


def _refusal_reason(status: Any, headers: Any, body: Any) -> Optional[str]:
    from app.services.price_service import shopify_named_read_refusal

    reason = shopify_named_read_refusal(status, headers, body)
    if reason == "throttled" and status != 429:
        return None  # a 503 is not a stop
    return reason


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
    """Write the stop of the host when the answer is a refusal. Never raises."""
    if not stop_enabled():
        return
    try:
        reason = _refusal_reason(status, headers, body)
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
    """``observe`` over a response object (the body is read only with the switch ON)."""
    if not stop_enabled():
        return
    try:
        status = getattr(resp, "status_code", None)
        headers = getattr(resp, "headers", None)
        body = getattr(resp, "text", None)
    except Exception:  # noqa: BLE001 - an odd response is no refusal
        return
    await observe(url, status, headers, body)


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
                return True
            _remember(host, found)
        _log_skip(host, now)
        return False
    except Exception:  # noqa: BLE001 - fail open
        return True
