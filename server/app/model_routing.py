"""Immutable model routing and privacy-preserving identifier helpers."""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass

from .config import Settings


@dataclass(frozen=True)
class RealtimeVariant:
    """All variables that must remain pinned for one Realtime session."""

    model: str
    reasoning_effort: str
    voice: str
    prompt_version: str
    protocol_version: str
    rollout_id: str = ""
    rollout_stage: str = "full_100"
    experiment_id: str = ""
    experiment_stage: str = ""
    candidate_experiment_arm: str = ""
    experiment_arm: str = "control_full"


@dataclass(frozen=True)
class TutorModelRoute:
    """Provider/model selection for one Regular-tutor decision stream."""

    provider: str
    model: str
    reasoning_or_thinking_level: str
    prompt_version: str = "regular_tutor_prompt_v2"
    schema_version: str = "tutor_decision_v1"
    rollout_id: str = ""
    rollout_stage: str = "full_100"
    experiment_id: str = ""
    experiment_stage: str = ""
    experiment_arm: str = "production_control"


def _hmac_unit_interval(*, secret: str, namespace: str, subject: str) -> float:
    digest = hmac.new(
        secret.encode("utf-8"),
        f"{namespace}:{subject}".encode("utf-8"),
        hashlib.sha256,
    ).digest()
    return int.from_bytes(digest[:8], "big") / float(1 << 64)


def privacy_preserving_id(
    subject: str | int, secret: str | None, *, namespace: str
) -> str | None:
    """Return a stable opaque HMAC identifier, or ``None`` when not configured."""

    if not secret:
        return None
    digest = hmac.new(
        secret.encode("utf-8"),
        f"{namespace}:{subject}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    prefix = "rwai_"
    # OpenAI safety identifiers are capped at 64 characters. Retaining 59 hex
    # characters still provides 236 bits of opaque HMAC output.
    return f"{prefix}{digest[: 64 - len(prefix)]}"


def is_realtime_rollout_eligible(settings: Settings, stable_subject: str) -> bool:
    """Return the immutable Phase 1 rollout assignment for one stable subject."""

    if not settings.enable_realtime_tutoring or settings.realtime_rollout_weight <= 0:
        return False
    if settings.realtime_rollout_weight >= 1:
        return True
    if not settings.realtime_rollout_id or not settings.realtime_rollout_salt:
        raise RuntimeError("Fractional Realtime rollout is missing its ID or salt")
    bucket = _hmac_unit_interval(
        secret=settings.realtime_rollout_salt,
        namespace=settings.realtime_rollout_id,
        subject=stable_subject,
    )
    return bucket < settings.realtime_rollout_weight


def resolve_realtime_variant(
    settings: Settings, stable_subject: str
) -> RealtimeVariant:
    """Resolve the full/mini arm exactly once without mutating shared settings."""

    model = settings.realtime_model
    arm = "configured_default"
    experiment_id = ""
    experiment_stage = ""
    candidate_arm = ""

    if not settings.realtime_full_enabled and not settings.realtime_mini_enabled:
        raise RuntimeError("At least one Realtime model arm must be enabled")
    if model == "gpt-realtime-2.1-mini" and not settings.realtime_mini_enabled:
        model = "gpt-realtime-2.1"
        arm = "mini_kill_switch_fallback"
    if model == "gpt-realtime-2.1" and not settings.realtime_full_enabled:
        model = "gpt-realtime-2.1-mini"
        arm = "full_kill_switch_fallback"

    if settings.realtime_experiment_id and (
        settings.realtime_experiment_enabled
        or settings.realtime_experiment_stage == "dark_validation"
    ):
        experiment_id = settings.realtime_experiment_id
        experiment_stage = settings.realtime_experiment_stage
        bucket = _hmac_unit_interval(
            secret=settings.realtime_experiment_salt,
            namespace=experiment_id,
            subject=stable_subject,
        )
        candidate_arm = (
            "mini"
            if bucket < settings.realtime_experiment_mini_weight
            else "control_full"
        )
        if not settings.realtime_experiment_enabled:
            if settings.realtime_full_enabled:
                model = "gpt-realtime-2.1"
                arm = "control_full"
            else:
                model = "gpt-realtime-2.1-mini"
                arm = "full_kill_switch_fallback"
        elif candidate_arm == "mini" and settings.realtime_mini_enabled:
            model = "gpt-realtime-2.1-mini"
            arm = "mini"
        elif settings.realtime_full_enabled:
            model = "gpt-realtime-2.1"
            arm = "control_full"
        else:
            model = "gpt-realtime-2.1-mini"
            arm = "full_kill_switch_fallback"

    return RealtimeVariant(
        model=model,
        reasoning_effort=settings.realtime_reasoning_effort,
        voice=settings.realtime_voice,
        prompt_version=settings.realtime_prompt_version,
        protocol_version=settings.realtime_protocol_version,
        rollout_id=settings.realtime_rollout_id,
        rollout_stage=settings.realtime_rollout_stage,
        experiment_id=experiment_id,
        experiment_stage=experiment_stage,
        candidate_experiment_arm=candidate_arm,
        experiment_arm=arm,
    )


def is_regular_tutor_rollout_eligible(settings: Settings, stable_subject: str) -> bool:
    """Return the immutable Phase 3 Gemini assignment for one stable subject."""

    if (
        settings.regular_tutor_provider != "gemini"
        or settings.regular_tutor_rollout_weight <= 0
    ):
        return False
    if settings.regular_tutor_rollout_weight >= 1:
        return True
    if not settings.regular_tutor_rollout_id or not settings.regular_tutor_rollout_salt:
        raise RuntimeError("Fractional Regular tutor rollout is missing its ID or salt")
    bucket = _hmac_unit_interval(
        secret=settings.regular_tutor_rollout_salt,
        namespace=settings.regular_tutor_rollout_id,
        subject=stable_subject,
    )
    return bucket < settings.regular_tutor_rollout_weight


def resolve_regular_tutor_route(
    settings: Settings, stable_subject: str
) -> TutorModelRoute:
    """Resolve a Regular-tutor route once for a session or evaluation scenario."""

    gemini_eligible = is_regular_tutor_rollout_eligible(settings, stable_subject)
    if gemini_eligible:
        route = TutorModelRoute(
            provider="gemini_interactions",
            model=settings.gemini_tutor_model,
            reasoning_or_thinking_level=settings.gemini_tutor_thinking_level,
            rollout_id=settings.regular_tutor_rollout_id,
            rollout_stage=settings.regular_tutor_rollout_stage,
        )
    else:
        route = TutorModelRoute(
            provider="openai_chat",
            model=settings.openai_tutor_model,
            reasoning_or_thinking_level=settings.openai_tutor_reasoning_effort,
            rollout_id=settings.regular_tutor_rollout_id,
            rollout_stage=settings.regular_tutor_rollout_stage,
            experiment_arm=(
                "phase3_openai_control"
                if settings.regular_tutor_provider == "gemini"
                else "openai_rollback"
            ),
        )

    if (
        not settings.regular_tutor_experiment_enabled
        or not settings.regular_tutor_experiment_id
    ):
        return route

    bucket = _hmac_unit_interval(
        secret=settings.regular_tutor_experiment_salt,
        namespace=settings.regular_tutor_experiment_id,
        subject=stable_subject,
    )
    flash_lite_cutoff = settings.regular_tutor_flash_lite_weight
    luna_cutoff = flash_lite_cutoff + settings.regular_tutor_luna_weight

    if bucket < flash_lite_cutoff:
        flash_lite_arm = (
            "flash_lite_low_rescue"
            if settings.regular_tutor_flash_lite_thinking_level == "low"
            else "flash_lite_minimal"
        )
        if settings.regular_tutor_flash_lite_enabled:
            return TutorModelRoute(
                provider="gemini_interactions",
                model="gemini-3.5-flash-lite",
                reasoning_or_thinking_level=(
                    settings.regular_tutor_flash_lite_thinking_level
                ),
                rollout_id=route.rollout_id,
                rollout_stage=route.rollout_stage,
                experiment_id=settings.regular_tutor_experiment_id,
                experiment_stage=settings.regular_tutor_experiment_stage,
                experiment_arm=flash_lite_arm,
            )
        route = TutorModelRoute(
            provider=route.provider,
            model=route.model,
            reasoning_or_thinking_level=route.reasoning_or_thinking_level,
            rollout_id=route.rollout_id,
            rollout_stage=route.rollout_stage,
            experiment_id=settings.regular_tutor_experiment_id,
            experiment_stage=settings.regular_tutor_experiment_stage,
            experiment_arm=f"{flash_lite_arm}_kill_switch_fallback",
        )
        return route
    if bucket < luna_cutoff:
        luna_arm = (
            "luna_medium_rescue"
            if settings.regular_tutor_luna_reasoning_effort == "medium"
            else "luna_low"
        )
        if settings.regular_tutor_luna_enabled:
            return TutorModelRoute(
                provider="openai_responses",
                model="gpt-5.6-luna",
                reasoning_or_thinking_level=(
                    settings.regular_tutor_luna_reasoning_effort
                ),
                rollout_id=route.rollout_id,
                rollout_stage=route.rollout_stage,
                experiment_id=settings.regular_tutor_experiment_id,
                experiment_stage=settings.regular_tutor_experiment_stage,
                experiment_arm=luna_arm,
            )
        route = TutorModelRoute(
            provider=route.provider,
            model=route.model,
            reasoning_or_thinking_level=route.reasoning_or_thinking_level,
            rollout_id=route.rollout_id,
            rollout_stage=route.rollout_stage,
            experiment_id=settings.regular_tutor_experiment_id,
            experiment_stage=settings.regular_tutor_experiment_stage,
            experiment_arm=f"{luna_arm}_kill_switch_fallback",
        )
        return route
    return TutorModelRoute(
        provider=route.provider,
        model=route.model,
        reasoning_or_thinking_level=route.reasoning_or_thinking_level,
        rollout_id=route.rollout_id,
        rollout_stage=route.rollout_stage,
        experiment_id=settings.regular_tutor_experiment_id,
        experiment_stage=settings.regular_tutor_experiment_stage,
        experiment_arm="gemini_3_7_control",
    )


__all__ = [
    "RealtimeVariant",
    "TutorModelRoute",
    "is_regular_tutor_rollout_eligible",
    "is_realtime_rollout_eligible",
    "privacy_preserving_id",
    "resolve_realtime_variant",
    "resolve_regular_tutor_route",
]
