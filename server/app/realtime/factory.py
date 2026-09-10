"""Factory for creating realtime tutoring providers.

Selects the appropriate provider based on configuration.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from ..model_routing import privacy_preserving_id, resolve_realtime_variant
from .base import RealtimeTutorProvider

if TYPE_CHECKING:
    from ..config import Settings

logger = logging.getLogger(__name__)


def create_realtime_provider(
    settings: "Settings",
    *,
    stable_subject: str,
) -> RealtimeTutorProvider:
    """Create the OpenAI realtime tutor provider.

    Args:
        settings: Application settings

    Returns:
        An instance of the OpenAI realtime provider
    """
    variant = resolve_realtime_variant(settings, stable_subject)
    safety_identifier = privacy_preserving_id(
        stable_subject,
        settings.safety_identifier_hmac_secret,
        namespace="openai_safety_identifier",
    )
    logger.info(
        "REALTIME FACTORY: Creating OpenAI provider model=%s arm=%s "
        "experiment_stage=%s candidate_arm=%s",
        variant.model,
        variant.experiment_arm,
        variant.experiment_stage,
        variant.candidate_experiment_arm,
    )
    from .openai_provider import OpenAIRealtimeTutorProvider
    return OpenAIRealtimeTutorProvider(
        settings,
        variant=variant,
        safety_identifier=safety_identifier,
    )


__all__ = ["create_realtime_provider"]
