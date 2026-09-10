"""Realtime tutoring module.

Provides the released OpenAI Realtime tutoring implementation behind a
provider-neutral interface.

Usage:
    from app.realtime import create_realtime_provider
    provider = create_realtime_provider(settings, stable_subject="opaque-internal-id")
    await provider.start_session(context, callbacks...)
"""

from .base import (
    RealtimeSessionState,
    TutoringContext,
    RealtimeTutorProvider,
    AudioOutputCallback,
    AudioDoneCallback,
    TranscriptCallback,
    ToolCallCallback,
    SessionEndCallback,
)
from .factory import create_realtime_provider

__all__ = [
    # Factory
    "create_realtime_provider",
    # Base classes and types
    "RealtimeSessionState",
    "TutoringContext",
    "RealtimeTutorProvider",
    # Callback types
    "AudioOutputCallback",
    "AudioDoneCallback",
    "TranscriptCallback",
    "ToolCallCallback",
    "SessionEndCallback",
]
