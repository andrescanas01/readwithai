"""Single source of truth for the released OpenAI Realtime session contract."""

from __future__ import annotations

from typing import Any

from ..config import Settings
from ..model_routing import RealtimeVariant
from ..tutor_tools import get_tools_for_openai_realtime
from .base import TutoringContext


def build_realtime_session_config(
    *,
    context: TutoringContext,
    settings: Settings,
    variant: RealtimeVariant,
    create_response: bool = False,
) -> dict[str, Any]:
    """Build the GA session body shared by WebSocket and WebRTC transports."""

    return {
        "type": "realtime",
        "model": variant.model,
        "output_modalities": ["audio"],
        "instructions": context.to_system_prompt(),
        "audio": {
            "input": {
                "format": {
                    "type": settings.realtime_audio_format,
                    "rate": settings.realtime_audio_rate_hz,
                },
                "transcription": {"model": settings.transcription_model},
                "noise_reduction": {"type": "near_field"},
                "turn_detection": {
                    "type": "server_vad",
                    "threshold": 0.5,
                    "prefix_padding_ms": 300,
                    "silence_duration_ms": 1200,
                    "create_response": create_response,
                    "interrupt_response": True,
                },
            },
            "output": {
                "format": {
                    "type": settings.realtime_audio_format,
                    "rate": settings.realtime_audio_rate_hz,
                },
                "voice": variant.voice,
            },
        },
        "reasoning": {"effort": variant.reasoning_effort},
        "tools": get_tools_for_openai_realtime(include_session_control=True),
        "tool_choice": "auto",
        "max_output_tokens": 1024,
    }


def build_session_update(
    *, context: TutoringContext, settings: Settings, variant: RealtimeVariant
) -> dict[str, Any]:
    return {
        "type": "session.update",
        "session": build_realtime_session_config(
            context=context,
            settings=settings,
            variant=variant,
            create_response=False,
        ),
    }


__all__ = ["build_realtime_session_config", "build_session_update"]
