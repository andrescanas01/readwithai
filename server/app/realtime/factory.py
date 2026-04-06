"""Factory for creating realtime tutoring providers.

Selects the appropriate provider based on configuration.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from .base import RealtimeTutorProvider

if TYPE_CHECKING:
    from ..config import Settings

logger = logging.getLogger(__name__)


def create_realtime_provider(settings: "Settings") -> RealtimeTutorProvider:
    """Create the OpenAI realtime tutor provider.

    Args:
        settings: Application settings

    Returns:
        An instance of the OpenAI realtime provider
    """
    logger.info("REALTIME FACTORY: Creating OpenAI provider")
    from .openai_provider import OpenAIRealtimeTutorProvider
    return OpenAIRealtimeTutorProvider(settings)


__all__ = ["create_realtime_provider"]
