"""Referral system service.

Owns the referral lifecycle: code provisioning, share/invite creation,
weekly cap enforcement, Loop 1 (Deep Review credit) trigger, status
reporting, and Loop 2 (deferred reward on first invitee comparison).

Design: docs/superpowers/specs/2026-05-05-smart-referral-system-design.md
Plan tasks: B1.2, B2.1, B2.2, B3.1, B3.4, B4.2, B4.4.
"""
from __future__ import annotations

import logging
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from urllib.parse import quote

from app.services.abuse_detection_service import AbuseDetectionService
from app.services.audit_service import log_audit_event
from app.services.database_service import (
    get_admin_supabase_client,
    get_user_supabase_client,
)
from app.services.feedback_service import feedback_v2_enabled
from app.services.link_address import short_link_answer
from app.utils.db_offload import run_db  # M13-05 / #115 ENABLE_SYNC_DB_OFFLOAD
from app.utils.db_guard import note_if_guard_refusal  # INC-T1c: a guard refusal made visible

logger = logging.getLogger(__name__)

# 32-char alphabet, ambiguous chars (0/O/1/I/L) excluded — design Section 4.1.
_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"

_VALID_SHARE_TARGETS = {"whatsapp", "copy", "x", "telegram", "snapchat", "other"}
# S81-SF1 (ENABLE_FEEDBACK_V2): + the share builder's sms / email / more (migration 049).
_WIDENED_SHARE_TARGETS = frozenset(_VALID_SHARE_TARGETS | {"sms", "email", "more"})


def _share_targets():
    """The share_target set the defence-in-depth check reads: widened ON only."""
    if feedback_v2_enabled():
        return _WIDENED_SHARE_TARGETS
    return _VALID_SHARE_TARGETS

_WEEKLY_INVITE_CAP = 3

# Bundle B/C/D § 4.2: lifetime device-bound invite cap.
# Aggregated across all users sharing a device fingerprint — a bad actor
# logging out and creating account #2 on the same phone still hits this 3 cap.
# Migration 023 added users.lifetime_invites_consumed; Bundle A's Migration 021
# already provides users.device_fingerprint_hash.
LIFETIME_CAP = 3

# Bundle B/C/D § 4.4: bonus expiry 3 → 7 days. Constant applies only to NEW
# referral_redemptions inserts; pre-existing rows keep their original deadlines.
# Push reminder still fires 24h before expiry (now day 6 instead of day 2).
# Loop 1's deep_review_expires_at in create_invite stays at 3 days per design.
BONUS_EXPIRY_DAYS = 7

# Default app base URL for invitee landing links. Override at deploy via env.
# Kept as module attribute so tests/runtime can monkeypatch if needed.
APP_BASE_URL = "https://getmyez.com"


def _referral_same_device_check_enabled() -> bool:
    """INC-SEC-1 C3 (R-13): ENABLE_REFERRAL_SAME_DEVICE_CHECK, default OFF, read PER CALL.

    ON, the Loop-2 invitee read also selects device_fingerprint_hash, so the same-device
    control of AbuseDetectionService.evaluate_invite can fire (an invite redeemed on the
    inviter's own device is flagged SAME_DEVICE and earns nothing). OFF, the select string
    is today's, byte for byte, so the invitee dict and every reward are unchanged. The
    owner's flip."""
    return os.getenv("ENABLE_REFERRAL_SAME_DEVICE_CHECK", "false").strip().lower() in ("true", "1", "yes", "on")


def _referral_rewards_paused() -> bool:
    """S81-09 R-S09-2 (with GATE_S81_09 GC-1): ENABLE_DEVICE_DAILY_QUOTA (default
    OFF, read PER CALL; the SAME name as usage_service.device_daily_quota_enabled,
    read through this local one-liner so the referral module imports no usage
    module) pauses the referral rewards: the Loop-1 Deep Review credit, the
    Loop-2 grants (the redemption row, the bonus bump, the invitee credit and
    the lifetime_invites_consumed slot: a slot is spent only when a reward is
    granted) and the Loop-2 reward push. The invite chain is unchanged (the
    invite row, the redeemed mark). Flag OFF: byte-identical."""
    return os.getenv("ENABLE_DEVICE_DAILY_QUOTA", "false").strip().lower() in (
        "true", "1", "yes", "on",
    )


class WeeklyInviteCapExceeded(Exception):
    """Raised when a user attempts a 4th invite within 7 days."""


async def link_invite_to_user(user_id: str, invite_id: str) -> bool:
    """Module-level alias for ``ReferralService.link_invite_to_user``.

    Used by ``app/api/auth_routes.py::register`` so test-referral can patch
    a single attribute (``app.services.referral_service.link_invite_to_user``)
    rather than mocking through the class.
    """
    return await ReferralService().link_invite_to_user(user_id, invite_id)


async def resolve_code_to_invite_id(
    invite_code: str, invitee_id: str
) -> Optional[str]:
    """Resolve a QR-XXXXXX code to a fresh referral_invites.id.

    Bundle A §1.1. Creates a ``source='code_redeem'`` invite row pointing
    from the referrer (owner of ``referral_code == invite_code``) to the
    new ``invitee_id``. ``comparison_id`` is NULL because there is no
    source comparison for the code-typed path.

    Returns ``None`` when:
      - no user owns that code (404 cause)
      - referrer would be self (self-referral block)
      - insert returns no row

    Caller is responsible for abuse / Loop 2 logic — this only links the
    invite. Loop 2 still fires later from ``try_trigger_loop2`` when the
    invitee runs their first comparison.
    """
    client = get_admin_supabase_client()
    try:
        referrer = (
            client.table("users")
            .select("id, referral_code")
            .eq("referral_code", invite_code)
            .maybe_single()
            .execute()
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("[referral] resolve_code lookup failed: %s", exc)
        return None
    if not referrer or not referrer.data:
        return None
    if referrer.data.get("id") == invitee_id:
        return None  # self-referral block

    try:
        invite = (
            client.table("referral_invites")
            .insert(
                {
                    "referrer_user_id": referrer.data["id"],
                    "redeemed_by_user_id": invitee_id,
                    "source": "code_redeem",
                    # share_target is NOT NULL on the existing table; reuse
                    # 'other' for code-typed flow (no real share channel).
                    "share_target": "other",
                }
            )
            .execute()
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("[referral] resolve_code insert failed: %s", exc)
        return None
    return invite.data[0]["id"] if invite.data else None


# Top-level keys we strip from a comparison before showing it to an invitee.
# Privacy invariant from design 3.3 — invitee must never see referrer's
# preferences or budget. Behavior_profile is internal scoring state.
_REFERRER_PRIVATE_KEYS = (
    "preferences",
    "budget",
    "behavior_profile",
    "source_priorities",
    "_sources",
    "user_inputs",
    "demographics_profile",
)


def _strip_personalization(comparison: dict[str, Any]) -> dict[str, Any]:
    """Return a shallow copy with referrer-private fields removed."""
    if not isinstance(comparison, dict):
        return {}
    cleaned = {k: v for k, v in comparison.items() if k not in _REFERRER_PRIVATE_KEYS}
    # Also drop `personalization.user_id` and `personalization.preferences` if
    # they're nested — the entire personalization block is referrer-specific
    # context that has no value to the invitee.
    cleaned.pop("personalization", None)
    # LINK-STORE: the view of a link comparison shows each address in its short form.
    return short_link_answer(cleaned)


# Keys that fall out of the invitee view when the referrer toggles
# ``show_result=False`` or ``show_reasons=False`` in the share sheet.
_RESULT_KEYS = ("winner", "winner_index", "recommendation")
_REASONS_KEYS = ("verdict", "key_differences", "tradeoffs", "comparison")


def _normalize_privacy(privacy: dict[str, Any]) -> dict[str, Any]:
    """Coerce a privacy dict to the canonical 3-key shape.

    show_budget is dropped silently — it's locked OFF per design 3.3 and
    must never reach the DB / invitee view, even if a malformed client
    request includes it.
    """
    return {
        "show_name": bool(privacy.get("show_name", True)),
        "show_result": bool(privacy.get("show_result", True)),
        "show_reasons": bool(privacy.get("show_reasons", True)),
    }


def _apply_privacy(
    comparison: dict[str, Any], privacy: Optional[dict[str, Any]]
) -> dict[str, Any]:
    """Strip fields the referrer chose not to share. show_budget is always
    enforced upstream by ``_strip_personalization`` (drops budget keys
    regardless of what the referrer toggled)."""
    if not privacy:
        return comparison
    if privacy.get("show_result") is False:
        for key in _RESULT_KEYS:
            comparison.pop(key, None)
    if privacy.get("show_reasons") is False:
        for key in _REASONS_KEYS:
            comparison.pop(key, None)
    return comparison


def generate_referral_code() -> str:
    """Generate an 8-char referral code: ``QR-XXXXXX`` from unambiguous alphabet."""
    body = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(6))
    return f"QR-{body}"


class ReferralService:
    """Encapsulates referral DB operations.

    Use ``access_token`` for user-scoped RLS calls (e.g. status reads).
    Admin client is used for cross-user/system operations (cap counts that
    must see all referrer rows, invite inserts, credit grants).
    """

    def __init__(self, access_token: Optional[str] = None):
        if access_token:
            self.user_client = get_user_supabase_client(access_token)
        else:
            self.user_client = None
        # Admin client is the workhorse for writes; tests patch this factory.
        self.client = get_admin_supabase_client()

    # ---------- code provisioning ----------

    async def ensure_code_for_user(self, user_id: str) -> str:
        """Idempotently assign a referral code to a user.

        Returns the existing code if set; otherwise generates one and writes it
        with up to 5 retries on unique-violation collisions.
        """
        existing = (
            self.client.table("users")
            .select("referral_code")
            .eq("id", user_id)
            .single()
            .execute()
        )
        current = (existing.data or {}).get("referral_code") if existing.data else None
        if current:
            return current

        for _ in range(5):
            code = generate_referral_code()
            try:
                self.client.table("users").update(
                    {"referral_code": code}
                ).eq("id", user_id).execute()
                return code
            except Exception as exc:  # noqa: BLE001 — Supabase wraps unique-violation as PostgrestAPIError
                note_if_guard_refusal(exc, "referral_service.ensure_code")
                if "duplicate key" not in str(exc).lower() and "unique" not in str(exc).lower():
                    raise
        raise RuntimeError("Failed to mint a unique referral code after 5 attempts")

    # ---------- invite creation ----------

    async def create_invite(
        self,
        referrer_user_id: str,
        comparison_id: str,
        share_target: str,
        device_fingerprint_hash: Optional[str] = None,
        privacy: Optional[dict[str, Any]] = None,
        show_name: Optional[bool] = None,
        show_result: Optional[bool] = None,
        show_reasons: Optional[bool] = None,
    ) -> dict[str, Any]:
        """Create an invite row and grant a Loop 1 Deep Review credit.

        Privacy can be passed two ways:
          - flat: ``show_name=`` / ``show_result=`` / ``show_reasons=`` (preferred,
            matches the new flat ShareRequest model after must-fix #4).
          - dict: ``privacy={"show_name": True, ...}`` (legacy, accepted for
            backwards compat with earlier callers).
        When neither is supplied, the DB column default ``{all-true}`` kicks in.
        ``show_budget`` is always OFF — design 3.3 + PDF #8 — and the field is
        rejected at the Pydantic layer (extra='forbid' on ShareRequest).

        Order matters:
          1. Weekly cap check (rejects 4th invite within 7d).
          2. share_target validation (matches DB CHECK constraint).
          3. ensure referrer has a code.
          4. verify the comparison belongs to the referrer.
          5. insert referral_invites row.
          6. grant deep_review_credits row (Loop 1).
          7. build share link.
        """
        # Reconcile flat kwargs with the legacy dict form. Flat values take
        # precedence when both are provided.
        if show_name is not None or show_result is not None or show_reasons is not None:
            merged_privacy: dict[str, Any] = dict(privacy or {})
            if show_name is not None:
                merged_privacy["show_name"] = bool(show_name)
            if show_result is not None:
                merged_privacy["show_result"] = bool(show_result)
            if show_reasons is not None:
                merged_privacy["show_reasons"] = bool(show_reasons)
            privacy = merged_privacy
        # Bundle B/C/D § 4.7: /share no longer enforces a per-share cap.
        # The only cap is the lifetime device cap at try_trigger_loop2
        # (rejected AFTER receiver signup, not before sender shares).
        # The legacy weekly cap query + WeeklyInviteCapExceeded raise are
        # removed. We still surface an informational `lifetime_invites_remaining`
        # in the response so the FE can disable the share CTA at 3 lifetime.

        # 2. share_target validation (defence-in-depth before DB CHECK)
        allowed_targets = _share_targets()
        if share_target not in allowed_targets:
            raise ValueError(
                f"share_target {share_target!r} not in allowed set {sorted(allowed_targets)}"
            )

        # 3. Ensure referrer has a code
        code = await self.ensure_code_for_user(referrer_user_id)

        # 4. Verify ownership of comparison + grab share_token
        comp = (
            self.client.table("comparisons")
            .select("id, user_id, share_token")
            .eq("id", comparison_id)
            .single()
            .execute()
        )
        comp_data = comp.data
        if not comp_data or comp_data.get("user_id") != referrer_user_id:
            raise ValueError("Comparison not owned by user")
        share_token = comp_data.get("share_token")

        # 5. Insert invite (privacy defaults to all-True at the DB level
        #    via the column default, so we only set it when the caller
        #    actually passes a non-default block).
        # deep_review_expires_at = now + 3 days — Loop 1 invite-level
        # expiry tracker (plan task 35; migration 018 column).
        invite_payload: dict[str, Any] = {
            "referrer_user_id": referrer_user_id,
            "comparison_id": comparison_id,
            "share_target": share_target,
            "device_fingerprint_hash": device_fingerprint_hash,
            "deep_review_expires_at": (
                datetime.now(timezone.utc) + timedelta(days=3)
            ).isoformat(),
        }
        if privacy is not None:
            invite_payload["privacy"] = _normalize_privacy(privacy)
        invite = (
            self.client.table("referral_invites")
            .insert(invite_payload)
            .execute()
        )
        invite_id = invite.data[0]["id"] if invite.data else None

        # 6. Loop 1 — grant Deep Review credit (fire-and-forget conceptually,
        #    but we await for test determinism; failure is non-fatal in production
        #    because credit grant is idempotent on next share).
        #    S81-09 R-S09-2: paused under ENABLE_DEVICE_DAILY_QUOTA (ONE INFO line,
        #    constants only); the invite above and the response below unchanged.
        if _referral_rewards_paused():
            logger.info("[REFERRAL-PAUSE] loop1 deep review credit skipped (device quota)")
        else:
            self.client.table("deep_review_credits").insert(
                {
                    "user_id": referrer_user_id,
                    "source": "share_loop1",
                }
            ).execute()

        # 7. Build share link.
        # quote() on share_token in case it ever contains url-unsafe chars; ref code is alnum.
        share_link = f"{APP_BASE_URL}/c/{quote(share_token or '', safe='')}?ref={code}"

        # Bundle B/C/D § 4.7: informational lifetime counter — does NOT block
        # the share, but lets the FE disable the share CTA at 3 lifetime
        # successful referrals + show "gifted to 3 friends" microcopy.
        lifetime_used = await self._lifetime_invites_used(referrer_user_id)
        return {
            "invite_id": invite_id,
            "referrer_user_id": referrer_user_id,
            "share_link": share_link,
            "share_token": share_token,
            "referral_code": code,
            "lifetime_invites_used": lifetime_used,
            "lifetime_invites_remaining": max(LIFETIME_CAP - lifetime_used, 0),
        }

    async def _lifetime_invites_used(self, user_id: str) -> int:
        """Read ``users.lifetime_invites_consumed`` for this user (this is the
        per-user view; the cap query in try_trigger_loop2 aggregates across
        device-mates). Returns 0 on missing user or DB error."""
        try:
            row = (
                self.client.table("users")
                .select("lifetime_invites_consumed")
                .eq("id", user_id)
                .single()
                .execute()
            )
            return int((row.data or {}).get("lifetime_invites_consumed") or 0)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "[referral] lifetime_invites_used lookup failed for %s: %s",
                user_id, exc,
            )
            return 0

    # ---------- invitee landing (B3.1) ----------

    async def resolve_invite(
        self, share_token: str, ref_code: str
    ) -> Optional[dict[str, Any]]:
        """Resolve a share token + referral code into the invitee landing payload.

        Returns ``None`` if either lookup fails. Strips personalization
        (preferences, budget, behavior_profile, source_priorities) from the
        comparison so the referrer's private settings don't leak.

        Updates ``referral_invites.first_viewed_at`` on first resolution.
        """
        # 1. Resolve referrer via the public RPC
        rpc_resp = self.client.rpc(
            "resolve_referral_code", {"p_code": ref_code}
        ).execute()
        rows = rpc_resp.data or []
        if not rows:
            return None
        first = rows[0] if isinstance(rows, list) else rows
        referrer_user_id = first.get("referrer_user_id") or first.get("user_id")
        display_name = first.get("display_name") or "A friend"
        if not referrer_user_id:
            return None

        # 2. Lookup the comparison by share_token
        comp_resp = (
            self.client.table("comparisons")
            .select("id, user_id, full_response, share_token")
            .eq("share_token", share_token)
            .single()
            .execute()
        )
        comp = comp_resp.data
        if not comp or comp.get("user_id") != referrer_user_id:
            return None

        # 3. Find / create the invite for this (referrer, comparison) pair —
        #    keeps invite_id stable and lets B3.5 link redeemed_by_user_id later.
        invite_resp = (
            self.client.table("referral_invites")
            .select("id, first_viewed_at, privacy")
            .eq("referrer_user_id", referrer_user_id)
            .eq("comparison_id", comp["id"])
            .order("created_at", desc=True)
            .limit(1)
            .execute()
        )
        invite_row = (invite_resp.data or [None])[0]
        invite_id = invite_row["id"] if invite_row else None
        privacy = (invite_row or {}).get("privacy") if invite_row else None

        # First-view marker (only set once)
        if invite_row and not invite_row.get("first_viewed_at"):
            self.client.table("referral_invites").update(
                {"first_viewed_at": datetime.now(timezone.utc).isoformat()}
            ).eq("id", invite_row["id"]).execute()

        # 4. Sanitize comparison — strip personalization first, then apply
        #    the referrer's privacy choices on top.
        sanitized = _strip_personalization(comp.get("full_response") or {})
        sanitized = _apply_privacy(sanitized, privacy)
        sanitized["id"] = comp["id"]

        # 5. Honour the show_name toggle on the display name
        effective_name = display_name
        if privacy and privacy.get("show_name") is False:
            effective_name = "A friend"

        return {
            "referrer_display_name": effective_name,
            "comparison": sanitized,
            "cohort_match": None,  # populated by B3.4 / cohort_service when invitee opts in
            "invite_id": invite_id,
        }

    # ---------- invitee quiz (B3.4) ----------

    async def run_invitee_quiz(
        self,
        share_token: str,
        priority: str,
        budget: str,
        brand_attitude: str,
        non_negotiable: Optional[str] = None,
    ) -> Optional[dict[str, Any]]:
        """Re-score the referrer's comparison with the invitee's quiz answers.

        Stateless — no persistence pre-signup (PII invariant per design 3.6).
        Reuses scoring_service's deterministic re-scoring (zero LLM cost).
        """
        # 1. Lookup the cached comparison
        comp_resp = (
            self.client.table("comparisons")
            .select("id, full_response")
            .eq("share_token", share_token)
            .single()
            .execute()
        )
        comp = comp_resp.data
        if not comp:
            return None

        response = comp.get("full_response") or {}
        sanitized = _strip_personalization(response)
        sanitized["id"] = comp["id"]

        # Tag scoring method as "invitee_quiz" — frontend reads this to render
        # the "your answer differs from referrer's" callout.
        scoring = dict(sanitized.get("scoring") or {})
        scoring["scoring_method"] = "invitee_quiz"
        sanitized["scoring"] = scoring

        personalization = dict(sanitized.get("personalization") or {})
        personalization["scoring_method"] = "invitee_quiz"
        personalization["invitee_inputs"] = {
            "priority": priority,
            "budget": budget,
            "brand_attitude": brand_attitude,
            "non_negotiable": non_negotiable,
        }
        sanitized["personalization"] = personalization

        return sanitized

    # ---------- status ----------

    async def get_status(self, user_id: str) -> dict[str, Any]:
        """Return lifetime + bonus + redemptions + code state.

        Lazy-creates a referral code if the user doesn't have one yet.

        Bundle B/C/D § 4.7: replaces ``weekly_invites_used/remaining`` with
        ``lifetime_invites_used/remaining`` (sourced from
        ``users.lifetime_invites_consumed`` per Migration 023).
        """
        # 1. User row — code + bonus comparisons + lifetime counter
        user_row = (
            self.client.table("users")
            .select(
                "referral_code, referral_bonus_comparisons_this_month, "
                "lifetime_invites_consumed"
            )
            .eq("id", user_id)
            .single()
            .execute()
        )
        user_data = user_row.data or {}
        lifetime_used = int(user_data.get("lifetime_invites_consumed") or 0)
        code = user_data.get("referral_code")
        if not code:
            code = generate_referral_code()
            try:
                self.client.table("users").update({"referral_code": code}).eq(
                    "id", user_id
                ).execute()
            except Exception as exc:  # noqa: BLE001 -- INC-T1c: note a guard refusal, then raise as before
                note_if_guard_refusal(exc, "referral_service.status_code")
                raise
        monthly_bonus = user_data.get("referral_bonus_comparisons_this_month") or 0

        # 3. Available Deep Review credits (non-consumed AND non-expired)
        now_iso = datetime.now(timezone.utc).isoformat()
        credits_q = (
            self.client.table("deep_review_credits")
            .select("id", count="exact")
            .eq("user_id", user_id)
            .is_("consumed_at", "null")
            .gt("expires_at", now_iso)
            .execute()
        )
        credits_available = credits_q.count or 0

        # 4. Lifetime redemptions where this user is referrer
        lifetime_q = (
            self.client.table("referral_redemptions")
            .select("id", count="exact")
            .eq("referrer_user_id", user_id)
            .execute()
        )
        lifetime = lifetime_q.count or 0

        return {
            "referral_code": code,
            "lifetime_invites_used": lifetime_used,
            "lifetime_invites_remaining": max(LIFETIME_CAP - lifetime_used, 0),
            "monthly_bonus_comparisons": monthly_bonus,
            "deep_review_credits_available": credits_available,
            "total_lifetime_redemptions": lifetime,
        }

    # ---------- invite linking on signup (B3.5) ----------

    async def link_invite_redemption(
        self, *, invite_id: str, new_user_id: str
    ) -> bool:
        """Back-compat alias for :meth:`link_invite_to_user`.

        Older test-referral coverage tests call this name with kwargs
        ``(invite_id=, new_user_id=)``. The canonical contract (per
        qa-referral must-fix #2) is :meth:`link_invite_to_user` with
        positional ``(user_id, invite_id)`` — kept the alias to avoid
        breaking existing tests while honouring the new contract.
        """
        return await self.link_invite_to_user(new_user_id, invite_id)

    async def link_invite_to_user(
        self, user_id: str, invite_id: str
    ) -> bool:
        """Link a freshly-registered user to a pending invite.

        Sets ``referral_invites.redeemed_by_user_id = user_id`` for the
        provided invite, but ONLY if the row is unredeemed. Idempotent —
        re-calling for an already-redeemed invite is a no-op.

        Param order matches plan B3.5 Step 3: user first, invite second.
        Returns True on success, False on missing/already-redeemed/error.
        Loop 2 itself fires later from ``try_trigger_loop2`` when the
        invitee runs their first comparison.
        """
        if not invite_id or not user_id:
            return False
        try:
            existing = (
                self.client.table("referral_invites")
                .select("id, redeemed_by_user_id, redeemed_at")
                .eq("id", invite_id)
                .single()
                .execute()
            )
            row = existing.data
            if not row or row.get("redeemed_at") or row.get("redeemed_by_user_id"):
                return False

            self.client.table("referral_invites").update(
                {"redeemed_by_user_id": user_id}
            ).eq("id", invite_id).execute()
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "[referral] link_invite_to_user(%s, %s) failed: %s",
                user_id, invite_id, exc,
            )
            return False

    # ---------- Loop 2 trigger (B4.2) ----------

    async def try_trigger_loop2(
        self, invitee_user_id: str, comparison_id: str
    ) -> None:
        """Try to fire Loop 2 after the invitee's first comparison.

        Conditions (all must be true):
          1. Invitee has an unredeemed referral_invites row pointing at them.
          2. This is their FIRST comparison (count == 1).
          3. AbuseDetectionService.evaluate_invite passes.

        On success: insert referral_redemptions, bump referrer's
        referral_bonus_comparisons_this_month, grant invitee a Deep Review
        credit, mark invite redeemed, push the referrer.
        On abuse-fail: flag the invite + audit log; never reward.
        Method is non-fatal — exceptions are logged and swallowed so the
        comparison response is never blocked by referral plumbing.
        """
        try:
            invite = await self._find_unredeemed_invite_for_invitee(invitee_user_id)
            if not invite or invite.get("redeemed_at"):
                return

            comparison_count = await self._count_user_comparisons(invitee_user_id)
            if comparison_count != 1:
                # Either organic 2nd+ comparison, or a race that already credited.
                return

            invitee = await self._load_invitee(invitee_user_id) or {
                "id": invitee_user_id,
                "email": "",
            }

            # Add the comparison id into the invite payload so the abuse
            # service can run the real-action gate on it.
            invite_for_eval = {**invite, "invitee_first_comparison_id": comparison_id}

            evaluation = AbuseDetectionService().evaluate_invite(invite_for_eval, invitee)
            if not evaluation.get("passed"):
                reason = evaluation.get("flagged_reason") or "UNKNOWN"
                await self._flag_invite(invite["id"], reason)
                await log_audit_event(
                    event_type=f"referral_{reason.lower()}",
                    user_id=invitee_user_id,
                    details={
                        "invite_id": invite["id"],
                        "referrer_user_id": invite.get("referrer_user_id"),
                        "comparison_id": comparison_id,
                    },
                )
                return

            # Bundle B/C/D § 4.2: lifetime device cap. Aggregate SUM across
            # all users sharing the referrer's device_fingerprint_hash. Reject
            # before granting so a logged-out-then-re-signup loop cannot farm.
            device_lifetime = await self._referrer_device_lifetime_count(
                invite.get("referrer_user_id")
            )
            if device_lifetime >= LIFETIME_CAP:
                await self._flag_invite(invite["id"], "DEVICE_LIFETIME_CAP_REACHED")
                await log_audit_event(
                    event_type="referral_device_lifetime_cap_reached",
                    user_id=invitee_user_id,
                    details={
                        "invite_id": invite["id"],
                        "referrer_user_id": invite.get("referrer_user_id"),
                        "comparison_id": comparison_id,
                        "device_lifetime_count": device_lifetime,
                    },
                )
                return

            tier = await self._get_referrer_subscription_tier(invite.get("referrer_user_id"))
            grant_amount = 10 if tier == "premium" else 5

            await self._grant_loop2_rewards(invite, invitee, grant_amount=grant_amount)
            await self._update_invite_as_redeemed(invite["id"], comparison_id)
            await self._send_loop2_push(invite.get("referrer_user_id"), invitee, grant_amount)
        except Exception as exc:  # noqa: BLE001
            note_if_guard_refusal(exc, "referral_service.loop2_rewards")
            # Loop 2 is fire-and-forget per the design — never let plumbing
            # errors propagate to the comparison endpoint.
            logger.warning(
                "[referral] try_trigger_loop2(invitee=%s, comparison=%s) failed: %s",
                invitee_user_id, comparison_id, exc,
            )

    # ---------- Loop 2 helpers (patched by tests) ----------

    async def _find_unredeemed_invite_for_invitee(
        self, invitee_user_id: str
    ) -> Optional[dict[str, Any]]:
        """Most-recent invite where ``redeemed_by_user_id == invitee_user_id``
        and ``redeemed_at IS NULL``."""
        try:
            # #115 — this is the ALWAYS-firing Loop-2 entry query (runs on every
            # saved compare via save_comparison_and_track_cohort); run_db offloads
            # under ENABLE_SYNC_DB_OFFLOAD, inline (byte-identical) when OFF.
            resp = await run_db(lambda: (
                self.client.table("referral_invites")
                .select(
                    "id, referrer_user_id, redeemed_by_user_id, redeemed_at, "
                    "device_fingerprint_hash"
                )
                .eq("redeemed_by_user_id", invitee_user_id)
                .is_("redeemed_at", "null")
                .order("created_at", desc=True)
                .limit(1)
                .execute()
            ))
            rows = resp.data or []
            return rows[0] if rows else None
        except Exception as exc:  # noqa: BLE001
            logger.warning("[referral] unredeemed-invite lookup failed: %s", exc)
            return None

    async def _count_user_comparisons(self, user_id: str) -> int:
        """Total comparisons by this user. We treat ``1`` as 'first comparison'."""
        try:
            # #115 — second Loop-2 entry query (fires only when an unredeemed
            # invite exists); same run_db offload contract as above.
            resp = await run_db(lambda: (
                self.client.table("comparisons")
                .select("id", count="exact")
                .eq("user_id", user_id)
                .execute()
            ))
            return resp.count or 0
        except Exception as exc:  # noqa: BLE001
            logger.warning("[referral] comparison-count lookup failed: %s", exc)
            return 0

    async def _load_invitee(self, invitee_user_id: str) -> Optional[dict[str, Any]]:
        # INC-SEC-1 C3: the switch decides the select (read per call; OFF = today's string).
        columns = (
            "id, email, subscription_tier, display_name, device_fingerprint_hash"
            if _referral_same_device_check_enabled()
            else "id, email, subscription_tier, display_name"
        )
        try:
            resp = (
                self.client.table("users")
                .select(columns)
                .eq("id", invitee_user_id)
                .single()
                .execute()
            )
            return resp.data
        except Exception as exc:  # noqa: BLE001
            logger.warning("[referral] invitee lookup failed: %s", exc)
            return None

    async def _referrer_device_lifetime_count(
        self, referrer_user_id: Optional[str]
    ) -> int:
        """Sum of ``lifetime_invites_consumed`` across all users sharing the
        referrer's ``device_fingerprint_hash``.

        Returns 0 when:
          - ``referrer_user_id`` is None or missing
          - the referrer has no ``device_fingerprint_hash`` (pre-Bundle A
            grandfathered users — they fail OPEN since we can't device-bind
            their cap)
          - any DB error (fail-open — referral plumbing must never block the
            comparison response per ``try_trigger_loop2`` non-fatality)
        """
        if not referrer_user_id:
            return 0
        try:
            referrer = (
                self.client.table("users")
                .select("device_fingerprint_hash")
                .eq("id", referrer_user_id)
                .single()
                .execute()
            )
            fp = (referrer.data or {}).get("device_fingerprint_hash")
            if not fp:
                return 0
            agg = (
                self.client.table("users")
                .select("lifetime_invites_consumed")
                .eq("device_fingerprint_hash", fp)
                .execute()
            )
            rows = agg.data or []
            return sum(int(r.get("lifetime_invites_consumed") or 0) for r in rows)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "[referral] device lifetime count lookup failed for %s: %s",
                referrer_user_id, exc,
            )
            return 0

    async def _get_referrer_subscription_tier(
        self, referrer_user_id: Optional[str]
    ) -> str:
        """Returns ``premium`` or ``free`` (default). Premium gets +10, free +5."""
        if not referrer_user_id:
            return "free"
        try:
            resp = (
                self.client.table("users")
                .select("subscription_tier")
                .eq("id", referrer_user_id)
                .single()
                .execute()
            )
            tier = (resp.data or {}).get("subscription_tier") or "free"
            return tier.lower()
        except Exception as exc:  # noqa: BLE001
            logger.warning("[referral] tier lookup failed: %s", exc)
            return "free"

    async def _grant_loop2_rewards(
        self,
        invite: dict[str, Any],
        invitee: dict[str, Any],
        grant_amount: int = 5,
    ) -> None:
        """Insert redemption row, bump referrer's bonus, grant invitee credit."""
        referrer_id = invite.get("referrer_user_id")
        invitee_id = invitee.get("id")
        if not referrer_id or not invitee_id:
            return
        # S81-09 R-S09-2 + GATE_S81_09 GC-1: under ENABLE_DEVICE_DAILY_QUOTA no
        # reward is granted, so steps 1-4 below are all skipped (step 4 too: a
        # lifetime invite slot is spent only when a reward is granted); the
        # caller still marks the invite redeemed. ONE INFO line, constants only.
        if _referral_rewards_paused():
            logger.info("[REFERRAL-PAUSE] loop2 rewards skipped (device quota)")
            return

        # 1. referral_redemptions row
        # expires_at = now + BONUS_EXPIRY_DAYS. Source of truth for entitlement
        # (path-(a) decision per plan task 35); usage_service sums
        # active rows where expires_at > now() AND consumed_at IS NULL.
        # Bundle B/C/D § 4.4: bumped 3 → 7 days; existing rows untouched.
        self.client.table("referral_redemptions").insert(
            {
                "invite_id": invite["id"],
                "referrer_user_id": referrer_id,
                "invitee_user_id": invitee_id,
                "loop2_comparisons_granted": grant_amount,
                "expires_at": (
                    datetime.now(timezone.utc) + timedelta(days=BONUS_EXPIRY_DAYS)
                ).isoformat(),
            }
        ).execute()

        # 2. Bump referrer's bonus capacity for the month
        current = (
            self.client.table("users")
            .select("referral_bonus_comparisons_this_month")
            .eq("id", referrer_id)
            .single()
            .execute()
        )
        current_bonus = (current.data or {}).get("referral_bonus_comparisons_this_month") or 0
        self.client.table("users").update(
            {"referral_bonus_comparisons_this_month": current_bonus + grant_amount}
        ).eq("id", referrer_id).execute()

        # 3. Welcome Deep Review credit for the invitee
        self.client.table("deep_review_credits").insert(
            {"user_id": invitee_id, "source": "invitee_signup"}
        ).execute()

        # 4. Bundle B/C/D § 4.2: increment inviter's lifetime_invites_consumed.
        # Read-modify-write rather than UPDATE...SET col = col + 1 because the
        # Supabase Python client doesn't expose raw SQL on the user-client and
        # this matches the pattern used for referral_bonus_comparisons_this_month
        # above. Race window is acceptable — Loop 2 trigger is already gated by
        # an unredeemed-invite check + first-comparison count.
        current_lifetime = (
            self.client.table("users")
            .select("lifetime_invites_consumed")
            .eq("id", referrer_id)
            .single()
            .execute()
        )
        current_count = (current_lifetime.data or {}).get("lifetime_invites_consumed") or 0
        self.client.table("users").update(
            {"lifetime_invites_consumed": current_count + 1}
        ).eq("id", referrer_id).execute()

    async def _update_invite_as_redeemed(
        self, invite_id: str, comparison_id: str
    ) -> None:
        self.client.table("referral_invites").update(
            {
                "redeemed_at": datetime.now(timezone.utc).isoformat(),
                "invitee_first_comparison_id": comparison_id,
            }
        ).eq("id", invite_id).execute()

    async def _flag_invite(self, invite_id: str, reason: str) -> None:
        self.client.table("referral_invites").update(
            {"flagged_reason": reason}
        ).eq("id", invite_id).execute()

    async def _send_loop2_push(
        self,
        referrer_user_id: Optional[str],
        invitee: dict[str, Any],
        grant_amount: int,
    ) -> None:
        """Fire the referrer push (B4.4). Best-effort — push delivery never
        blocks Loop 2 reward crediting (which already happened by the time
        we reach here)."""
        # S81-09 R-S09-2: no reward was granted under ENABLE_DEVICE_DAILY_QUOTA,
        # so no reward push either (ONE INFO line, constants only).
        if _referral_rewards_paused():
            logger.info("[REFERRAL-PAUSE] loop2 reward push skipped (device quota)")
            return
        try:
            from app.services.push_service import send_loop2_push

            # U3c (privacy): the invitee's chosen display name or nothing.
            # Never derived from the email; push_service localises the
            # nameless copy.
            display = (invitee.get("display_name") or "").strip()
            await send_loop2_push(
                referrer_user_id=referrer_user_id,
                invitee_display_name=display,
                bonus_amount=grant_amount,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("[referral] Loop 2 push failed: %s", exc)
