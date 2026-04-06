"""API routes for client-side realtime tutoring with OpenAI Agents SDK.

This module provides endpoints for generating ephemeral client secrets
that allow the frontend to establish direct WebRTC connections to OpenAI.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .config import get_settings
from .realtime.base import TutoringContext

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/realtime", tags=["realtime"])


class RealtimeSessionRequest(BaseModel):
    """Request body for creating a realtime tutoring session."""
    word: str
    word_index: int
    attempts: int
    weak_phonemes: Optional[List[str]] = None
    phoneme_history_summary: Optional[str] = None
    tools_already_tried: Optional[List[str]] = None
    story_title: str = ""
    story_context: str = ""


class RealtimeSessionResponse(BaseModel):
    """Response with ephemeral client secret and session config."""
    client_secret: str
    session_id: str
    instructions: str
    tools: List[Dict[str, Any]]
    voice: str = "coral"


# Tool definitions for the realtime tutor
TUTOR_TOOLS = [
    {
        "type": "function",
        "name": "cue_visual_attention",
        "description": "Highlight/pulse the word on screen to draw the child's attention. ALWAYS call this first before speaking!",
        "parameters": {
            "type": "object",
            "properties": {
                "style": {
                    "type": "string",
                    "enum": ["pulse", "highlight", "bounce"],
                    "description": "Visual animation style"
                }
            },
            "required": ["style"]
        }
    },
    {
        "type": "function",
        "name": "prompt_phonetic_sound",
        "description": "Focus attention on a specific sound/grapheme in the word with visual highlight",
        "parameters": {
            "type": "object",
            "properties": {
                "grapheme": {
                    "type": "string",
                    "description": "The letter(s) to highlight (e.g., 'c', 'ch', 'tion')"
                },
                "sound_description": {
                    "type": "string",
                    "description": "How to pronounce it (e.g., 'kuh', 'chuh')"
                }
            },
            "required": ["grapheme"]
        }
    },
    {
        "type": "function",
        "name": "model_blending_assist",
        "description": "Sound out the word in segments with visual display to help the child blend sounds",
        "parameters": {
            "type": "object",
            "properties": {
                "segments": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Word broken into blendable segments (e.g., ['cu', 'ri', 'ous'])"
                }
            },
            "required": ["segments"]
        }
    },
    {
        "type": "function",
        "name": "supply_word_model",
        "description": "Give the child the word (last resort when they're really stuck)",
        "parameters": {
            "type": "object",
            "properties": {
                "message": {
                    "type": "string",
                    "description": "Encouraging message to accompany giving the word"
                }
            },
            "required": []
        }
    },
    {
        "type": "function",
        "name": "end_tutoring_session",
        "description": "End the tutoring session. Call this when child reads the word correctly OR asks to skip.",
        "parameters": {
            "type": "object",
            "properties": {
                "success": {
                    "type": "boolean",
                    "description": "True if child read the word correctly, False if they skipped/gave up"
                },
                "reason": {
                    "type": "string",
                    "enum": ["word_correct", "child_skip", "max_turns", "tutor_decision"],
                    "description": "Why the session is ending"
                }
            },
            "required": ["success", "reason"]
        }
    }
]


@router.post("/session", response_model=RealtimeSessionResponse)
async def create_realtime_session(request: RealtimeSessionRequest) -> RealtimeSessionResponse:
    """Create an ephemeral client secret for WebRTC connection to OpenAI.

    The frontend uses this to establish a direct WebRTC connection to OpenAI's
    Realtime API for low-latency conversational tutoring.
    """
    settings = get_settings()

    if not settings.enable_realtime_tutoring:
        raise HTTPException(
            status_code=400,
            detail="Realtime tutoring is not enabled"
        )

    if not settings.realtime_client_side:
        raise HTTPException(
            status_code=400,
            detail="Client-side realtime is not enabled. Using server-side mode."
        )

    # Build tutoring context
    context = TutoringContext(
        word=request.word,
        word_index=request.word_index,
        attempts=request.attempts,
        azure_insights=None,  # Not available client-side
        phoneme_history_summary=request.phoneme_history_summary,
        tools_already_tried=request.tools_already_tried or [],
        story_title=request.story_title,
        story_context=request.story_context,
    )

    instructions = context.to_system_prompt()

    # Create ephemeral client secret via OpenAI API
    # POST https://api.openai.com/v1/realtime/sessions
    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                "https://api.openai.com/v1/realtime/sessions",
                headers={
                    "Authorization": f"Bearer {settings.openai_api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": "gpt-realtime",
                    "voice": "coral",  # Warm, friendly voice for children
                    "instructions": instructions,
                    "tools": TUTOR_TOOLS,
                    "turn_detection": {
                        "type": "server_vad",
                        "threshold": 0.5,
                        "silence_duration_ms": 1200,  # Give children time to sound out words
                        "prefix_padding_ms": 300,
                        "create_response": True,  # Auto-respond to child speech
                    },
                    "input_audio_transcription": {
                        "model": "whisper-1"
                    },
                    "modalities": ["audio", "text"],
                },
                timeout=10.0,
            )

            if response.status_code != 200:
                logger.error(f"OpenAI session creation failed: {response.status_code} {response.text}")
                raise HTTPException(
                    status_code=502,
                    detail=f"Failed to create OpenAI session: {response.text}"
                )

            data = response.json()
            logger.info(f"Created realtime session for word '{request.word}'")

            return RealtimeSessionResponse(
                client_secret=data.get("client_secret", {}).get("value", ""),
                session_id=data.get("id", ""),
                instructions=instructions,
                tools=TUTOR_TOOLS,
                voice="coral",
            )

    except httpx.TimeoutException:
        logger.error("Timeout creating OpenAI session")
        raise HTTPException(status_code=504, detail="Timeout creating session")
    except Exception as e:
        logger.error(f"Error creating realtime session: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/config")
async def get_realtime_config() -> Dict[str, Any]:
    """Get realtime tutoring configuration for the frontend."""
    settings = get_settings()
    return {
        "enabled": settings.enable_realtime_tutoring,
        "client_side": settings.realtime_client_side,
        "max_duration_seconds": settings.realtime_max_duration_seconds,
        "max_turns": settings.realtime_max_turns,
    }


__all__ = ["router"]
