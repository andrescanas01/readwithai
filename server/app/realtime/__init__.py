"""Realtime tutoring module.

Provides provider-based realtime tutoring implementations that can be
switched via configuration. Supports OpenAI Realtime API and Google
ADK bidi-streaming with Gemini.

Usage:
    from app.realtime import create_realtime_provider
    provider = create_realtime_provider(settings)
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
