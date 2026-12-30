"""Content moderation pipeline.

Four layers, all returning a uniform `SafetyResult`:

- L1 — query pre-filter (keyword/regex on raw user query, $0)
- L2 — shopping-result filter (drops unsafe items before GPT extraction, $0)
- L3 — output moderation (OpenAI omni-moderation-latest on assembled response, $0)
- L4 — vision moderation (same API as L3, wrapped over vision identification output, $0)

Spec ref: docs/superpowers/specs/2026-05-17-bundle-b-two-input-ux-design.md § 5.2.
"""
import asyncio
import json
import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

# MON1 LLM-CREDENTIAL-HEALTH: the stdlib-only credential-state leaf (never raises).
from app.services import llm_credential_health as _cred_health
from app.services.log_scrub import exc_place, exc_summary

logger = logging.getLogger(__name__)

_BLOCKLIST_PATH = Path(__file__).resolve().parent.parent / "data" / "content_blocklist.json"

# QA-requested seeded sentinel for end-to-end content-safety verification
# (spec sec 4.11 Q1). Hardcoded — deliberately NOT in content_blocklist.json
# (that file is committed to prod and should not contain test strings).
# Gated by an opt-in env var: production absence keeps prod fail-open semantics
# untouched. When ENABLE_CONTENT_SAFETY_TEST_SEEDS=true (staging / QA only),
# any L1 query or L3 output text containing this exact substring is treated
# as blocked, letting QA reproduce a CONTENT_UNAVAILABLE response without
# writing real offensive content into the audit log.
_TEST_SENTINEL = "CONTENT_SAFETY_TEST_BLOCK_ME_42"
_SENTINEL_REASON = "test_seed"


def _test_seeds_enabled() -> bool:
    """Cheap per-call env check — only fires the sentinel branch when set."""
    return os.environ.get("ENABLE_CONTENT_SAFETY_TEST_SEEDS", "false").lower() == "true"


def blocklist_precision_v2_enabled() -> bool:
    """W4-8 Half B (default OFF): select the ``v2`` blocklist lists. Read per
    call via ``os.getenv`` -- never cached at import or construction."""
    return os.getenv("ENABLE_BLOCKLIST_PRECISION_V2", "false").strip().lower() in (
        "true", "1", "yes", "on",
    )


def _boundary_alternation(escaped_terms: list[str]) -> re.Pattern:
    return re.compile(
        r"(?:^|[\s\W])(" + "|".join(escaped_terms) + r")(?=$|[\s\W])",
        flags=re.IGNORECASE | re.UNICODE,
    )


class _ExemptingPattern:
    """W4-8 Half B (ruling R11), the v2 matcher of one category: a token listed
    in ``v2.exempt`` does not block a text that also contains one of ITS OWN
    qualifiers (whole token, same boundary / escape / lowercase as the matcher);
    every other token of the category still blocks, in v1 list order."""

    def __init__(self, full: re.Pattern, terms: list[str],
                 qualifiers: dict[str, re.Pattern]) -> None:
        self._full = full
        self._terms = terms
        self._qualifiers = qualifiers
        self._reduced: dict[frozenset, Optional[re.Pattern]] = {}
        # Multi-word tokens: the only ones that can span a field boundary.
        self._spanning = [_boundary_alternation([t]) for t in terms
                          if re.search(r"\s", re.sub(r"\\(.)", r"\1", t, flags=re.DOTALL))]

    def search_fields(self, fields: list[str]):
        """Ruling R16c (the L2 title + snippet surface): a qualifier exempts a
        token only when both occur in the SAME field. The tokens are still found
        over the joined surface (v1 identity): one inside a field is exempted
        only by a qualifier in that field, and one that spans a field boundary
        is in no single field, so no qualifier exempts it."""
        joined = " ".join(fields)
        if not any(q.search(f) for f in fields for q in self._qualifiers.values()):
            return self._full.search(joined)
        for field in fields:
            m = self.search(field)
            if m:
                return m
        junction = -1
        for field in fields[:-1]:
            junction += len(field) + 1
            for pattern in self._spanning:
                m = pattern.search(joined)
                while m is not None and m.start(1) < junction:
                    if m.end(1) > junction:
                        return m
                    m = pattern.search(joined, m.start(1) + 1)
        return None

    def search(self, haystack: str):
        exempted = frozenset(t for t, q in self._qualifiers.items() if q.search(haystack))
        if not exempted:
            return self._full.search(haystack)
        if exempted not in self._reduced:
            kept = [t for t in self._terms if t not in exempted]
            self._reduced[exempted] = _boundary_alternation(kept) if kept else None
        pattern = self._reduced[exempted]
        return pattern.search(haystack) if pattern is not None else None


@dataclass(frozen=True)
class SafetyResult:
    """S81-07m2: `answered` False is a result without an answer about the text. It is not allowed,
    except from `moderate_vision_output`: there the names read from a photo go on (allowed True,
    answered False, the reason word kept)."""
    allowed: bool
    reason: Optional[str] = None
    blocklist_match: Optional[str] = None
    answered: bool = True  # S81-07m: False when the provider gave no answer about the text


# S81-07m: the parts of a product's `reviews` that are review text.
REVIEW_TEXT_KEYS = ("review_summary", "common_praises", "common_complaints")
# S81-07m: the page quotes that come with the review text.
REVIEW_QUOTE_KEYS = ("retailer_quotes", "review_source_quotes")
# S81-07m: under this many seconds the answer is no_time.
CHECK_MIN_SECONDS = 0.8


def _strings(value: Any) -> list[str]:
    """Every string inside a JSON value, in its own order."""
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, (list, tuple)):
        return [text for item in value for text in _strings(item)]
    return [value] if isinstance(value, str) else []


def write_up_text(comparison: dict, names: list[str]) -> str:
    """S81-07m: the write-up: every sentence of a verdict, then the product names."""
    return "\n".join(_strings([comparison, names]))


def review_text(products: list[dict]) -> str:
    """S81-07m: the review text of the products."""
    reviews = [p["reviews"] for p in products if isinstance(p.get("reviews"), dict)]
    return "\n".join(_strings([r.get(key) for r in reviews for key in REVIEW_TEXT_KEYS]))


def without_review_text(product: dict) -> dict:
    """S81-07m: a copy of the product without its review text and page quotes; the given objects stay as they are."""
    if not isinstance(product.get("reviews"), dict):
        return dict(product)
    left_out = REVIEW_TEXT_KEYS + REVIEW_QUOTE_KEYS
    kept = {key: value for key, value in product["reviews"].items() if key not in left_out}
    return {**product, "reviews": kept}


def _no_answer(reason: str) -> SafetyResult:
    return SafetyResult(allowed=False, reason=reason, answered=False)


async def _claude_answer(text: str) -> SafetyResult:
    """S81-07m: the moderation role's answer about a text within moderation_timeout() seconds:
    allowed, flagged (the category) or no answer. Never raises."""
    from app.services import llm_router as _llm_router
    try:
        allowed, reason = await asyncio.wait_for(
            _llm_router.moderate_with_claude(text), _llm_router.moderation_timeout())
    except asyncio.TimeoutError:
        return _no_answer("timeout")
    except Exception as exc:  # noqa: BLE001 - a stray error is no answer
        logger.warning("[content_safety] text check failed class=%s", type(exc).__name__)
        return _no_answer("unavailable")
    if not allowed and reason in _llm_router.MODERATION_NO_ANSWER:
        return _no_answer(reason)
    return SafetyResult(allowed=allowed, reason=reason)


def _photo_names_on_claude() -> bool:
    """S81-07m2: True while the moderation role decides anthropic for this request."""
    from app.services import llm_router as _llm_router
    return _llm_router.decide("moderation") == "anthropic"


class ContentSafetyService:
    def __init__(self) -> None:
        self._categories: dict[str, dict[str, list[str]]] = {}
        self._compiled: dict[str, re.Pattern] = {}
        self._compiled_v2: dict[str, re.Pattern] = {}
        self._load_blocklist()

    def _patterns(self) -> dict[str, re.Pattern]:
        return self._compiled_v2 if blocklist_precision_v2_enabled() else self._compiled

    def _load_blocklist(self) -> None:
        """Load + compile blocklist ONCE at construction time.

        Raises if the file is missing or malformed — the app MUST NOT start
        without a valid blocklist (security-critical, per spec § 1.1).
        """
        with _BLOCKLIST_PATH.open("r", encoding="utf-8") as fh:
            doc = json.load(fh)
        self._categories = doc.get("categories", {})
        for cat, lists in self._categories.items():
            terms = [re.escape(t.lower()) for t in lists.get("en", []) + lists.get("ar", [])]
            if terms:
                # Boundary lookaround works for both Latin (whitespace/punct) and
                # Arabic (no word-boundary semantics in regex). Anchors on start,
                # end, whitespace, or non-word chars.
                self._compiled[cat] = re.compile(
                    r"(?:^|[\s\W])(" + "|".join(terms) + r")(?=$|[\s\W])",
                    flags=re.IGNORECASE | re.UNICODE,
                )
        # W4-8 Half B: each "v2" list REPLACES its (category, lang) list; every
        # other list is the v1 list. Both compiled here, selected per call.
        # Ruling R11: the v2 lists equal v1; precision comes from v2.exempt.
        overrides = (doc.get("v2") or {}).get("categories", {})
        exempt = (doc.get("v2") or {}).get("exempt", {})
        for cat, lists in self._categories.items():
            merged = dict(lists)
            merged.update(overrides.get(cat, {}))
            terms = [re.escape(t.lower()) for t in merged.get("en", []) + merged.get("ar", [])]
            if terms:
                self._compiled_v2[cat] = re.compile(
                    r"(?:^|[\s\W])(" + "|".join(terms) + r")(?=$|[\s\W])",
                    flags=re.IGNORECASE | re.UNICODE,
                )
                qualifiers = {
                    re.escape(token.lower()): _boundary_alternation(
                        [re.escape(q.lower()) for q in quals])
                    for by_token in exempt.get(cat, {}).values()
                    for token, quals in by_token.items() if quals
                }
                if qualifiers:
                    self._compiled_v2[cat] = _ExemptingPattern(
                        self._compiled_v2[cat], terms, qualifiers)

    def check_query_intent(self, query: str) -> SafetyResult:
        """L1 — pre-flight blocklist check on raw user query."""
        if not query or not query.strip():
            return SafetyResult(allowed=True)
        # QA-only seeded sentinel (spec sec 4.11 Q1). Branch is dead in prod
        # (env var absent → _test_seeds_enabled returns False, no behavior
        # change). Match runs before the regex sweep so QA gets a deterministic
        # blocklist_match value back.
        if _test_seeds_enabled() and _TEST_SENTINEL in query:
            return SafetyResult(allowed=False, reason=_SENTINEL_REASON, blocklist_match=_TEST_SENTINEL)
        haystack = query.lower()
        for cat, pattern in self._patterns().items():
            m = pattern.search(haystack)
            if m:
                return SafetyResult(allowed=False, reason=cat, blocklist_match=m.group(1))
        return SafetyResult(allowed=True)

    def is_text_safe(self, text: str) -> bool:
        """L2 helper — boolean check for a single text blob (title + retailer,
        post-scrape product surface, etc). Used by Tier 1.5 ingestion points
        that don't have a Serper-shaped {title, snippet} item to filter.

        Returns True on empty/whitespace input — empty surface can't carry
        unsafe content, and an over-eager False here would silently drop
        legitimate price candidates with thin metadata.
        """
        if not text or not text.strip():
            return True
        haystack = text.lower()
        for pattern in self._patterns().values():
            if pattern.search(haystack):
                return False
        return True

    def filter_shopping_items(self, items: list[dict]) -> list[dict]:
        """L2 — drop unsafe shopping items before they reach GPT extraction.

        Item-level filter; drops are noisy on normal traffic so they are NOT
        audit-logged (only L1/L3/L4 hit admin_audit_log). Aggregate drop
        count is emitted as INFO.
        """
        if not items:
            return []
        safe: list[dict] = []
        dropped = 0
        patterns = self._patterns()
        for item in items:
            haystack = f"{item.get('title', '')} {item.get('snippet', '')}".lower()
            blocked = False
            for pattern in patterns.values():
                if isinstance(pattern, _ExemptingPattern):
                    # v2 only (ruling R16c): the exemption is decided per field.
                    hit = pattern.search_fields([f"{item.get('title', '')}".lower(),
                                                 f"{item.get('snippet', '')}".lower()])
                else:
                    hit = pattern.search(haystack)
                if hit:
                    blocked = True
                    break
            if blocked:
                dropped += 1
            else:
                safe.append(item)
        if dropped:
            logger.info("[content_safety] L2 dropped %d/%d shopping items", dropped, len(items))
        return safe

    async def moderate_output(self, text: str) -> SafetyResult:
        """L3 — OpenAI omni-moderation-latest on assembled response text.

        Fails OPEN on API exception (timeout, OpenAI outage) — Build
        Principle #4 says never block valid traffic on moderation flakiness.
        """
        if not text or not text.strip():
            return SafetyResult(allowed=True)
        # QA-only seeded sentinel (spec sec 4.11 Q1). Same dead-branch
        # discipline as L1 above — fires only when env var is set, returns
        # a deterministic SafetyResult so QA can assert against `reason`.
        if _test_seeds_enabled() and _TEST_SENTINEL in text:
            return SafetyResult(allowed=False, reason=_SENTINEL_REASON, blocklist_match=_TEST_SENTINEL)
        try:
            # S81-06 (2.9 / R-S06-6): the moderation role on Claude (dark until the
            # S81-07 parity set) fails CLOSED; its flag is the first read, so every
            # role flag OFF runs exactly the base call below.
            from app.services import llm_router as _llm_router
            if _llm_router.decide_moderation() == "anthropic":
                return await _claude_answer(text)
            # S81-12d: ON, the OpenAI moderation call is not made; the arm below fails
            # OPEN exactly as on today's 401. The Claude branch above is untouched.
            from app.services import api_budget_service as _abs
            _abs.stop_openai_egress_if_enabled("moderations")
            # Inline import — keeps module importable without OPENAI_API_KEY at process boot.
            from app.services.model_config import moderation_model
            from app.services.openai_service import get_client
            client = get_client()
            resp = await client.moderations.create(model=moderation_model(), input=text)
            _cred_health.note_success("openai", "moderation")
            r = resp.results[0]
            if r.flagged:
                scores = r.category_scores.model_dump() if hasattr(r.category_scores, "model_dump") else dict(r.category_scores)
                top = next(
                    (k for k, v in scores.items() if v and v > 0.5),
                    "unspecified",
                )
                return SafetyResult(allowed=False, reason=top)
        except Exception as e:
            # MON1: a non-openai exception (the Claude branch, a parse error) classifies
            # to no verdict, so only a credential answer of the moderation call moves it.
            _cred_health.note_failure("openai", e, "moderation")
            logger.warning(
                "[content_safety] L3 moderation API failed (fail-open): %s", exc_summary(e) + exc_place(e)
            )
        return SafetyResult(allowed=True)

    async def check_text(self, text: str, limit: Optional[float] = None) -> SafetyResult:
        """S81-07m: `moderate_output` within `limit` seconds (None: no limit). A limit under
        CHECK_MIN_SECONDS makes no call; it and a timeout are no answer. Never raises."""
        if limit is not None and limit < CHECK_MIN_SECONDS:
            return _no_answer("no_time")
        try:
            return await asyncio.wait_for(self.moderate_output(text), limit)
        except asyncio.TimeoutError:
            return _no_answer("timeout")

    async def moderate_vision_output(self, extracted: dict) -> SafetyResult:
        """L4 — L3 wrapper over GPT-4o-mini vision identification output.

        `extracted` is the vision_result dict (products list + raw_response).
        Joins product brand+name+size into a single text surface for the
        moderation API to evaluate.
        """
        products = extracted.get("products", []) or []
        text = " ".join(
            f"{p.get('brand', '')} {p.get('name', '')} {p.get('size_or_count', '')}".strip()
            for p in products
        ).strip()
        # S81-07m2: while the moderation role decides anthropic, names that get no answer go on:
        # allowed True, answered False and the reason word, with one constant log line. A flagged
        # result is returned as it is.
        if not _photo_names_on_claude():
            return await self.moderate_output(text)
        names_result = await self.moderate_output(text)
        if names_result.answered:
            return names_result
        logger.info("[TEXT_CHECK] photo names no answer reason=%s", names_result.reason)
        return SafetyResult(allowed=True, reason=names_result.reason, answered=False)


_service: Optional[ContentSafetyService] = None


def get_content_safety_service() -> ContentSafetyService:
    """Module-level singleton accessor — mirrors get_comparison_service shape."""
    global _service
    if _service is None:
        _service = ContentSafetyService()
    return _service
