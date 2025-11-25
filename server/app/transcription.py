"""Utilities for processing transcription results."""

from __future__ import annotations

import base64
import json
import logging
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any, AsyncIterator, Dict, Optional

from websockets.asyncio.client import connect, ClientConnection

from .config import Settings

logger = logging.getLogger(__name__)


@dataclass
class WordResult:
    word: str
    correct: bool
    similarity: float
    expected: str


@dataclass
class SessionState:
    story_id: str
    words: list[str]
    current_index: int = 0
    attempts: Dict[str, int] = field(default_factory=dict)

    def expected_word(self) -> str:
        return self.words[self.current_index] if self.current_index < len(self.words) else ""

    def register_attempt(self, transcript_word: str) -> WordResult:
        expected = self.expected_word()
        similarity = SequenceMatcher(None, expected.lower(), transcript_word.lower()).ratio()
        correct = similarity >= 0.85
        key = expected.lower()
        self.attempts[key] = self.attempts.get(key, 0) + 1
        if correct and self.current_index < len(self.words):
            self.current_index += 1
        return WordResult(word=transcript_word, correct=correct, similarity=similarity, expected=expected)

    @property
    def complete(self) -> bool:
        return self.current_index >= len(self.words)


class OpenAIRealtimeClient:
    """Thin wrapper around the OpenAI Realtime transcription WebSocket."""

    def __init__(self, settings: Settings):
        self._settings = settings
        self._session: Optional[ClientConnection] = None

    async def __aenter__(self) -> "OpenAIRealtimeClient":
        await self.connect()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        if self._session:
            await self._session.close()

    async def connect(self) -> None:
        logger.info("Attempting to connect to OpenAI Realtime API...")
        headers = {
            "Authorization": f"Bearer {self._settings.openai_api_key[:20]}...",  # Only log partial key for security
            "OpenAI-Beta": "realtime=v1",
        }
        try:
            self._session = await connect(
                "wss://api.openai.com/v1/realtime?model=gpt-4o-realtime-preview",
                additional_headers={
                    "Authorization": f"Bearer {self._settings.openai_api_key}",
                    "OpenAI-Beta": "realtime=v1",
                }
            )
            logger.info("OpenAI Realtime WebSocket connected successfully")
            await self._initialize_transcription()
            logger.info("OpenAI session initialized successfully")
        except Exception as e:
            logger.error(f"Failed to connect to OpenAI Realtime API: {type(e).__name__}: {str(e)}", exc_info=True)
            raise

    async def _initialize_transcription(self) -> None:
        assert self._session is not None
        payload = {
            "type": "session.update",
            "session": {
                "modalities": ["text"],
                "input_audio_format": "pcm16",
                "input_audio_transcription": {
                    "model": "whisper-1",
                },
                "turn_detection": None,  # Disable server VAD, use manual commits for word-by-word reading
            },
        }
        logger.info("Sending session.update to OpenAI")
        await self._session.send(json.dumps(payload))

        # Wait for OpenAI's response to confirm session was configured
        try:
            response = await self._session.recv()
            response_data = json.loads(response)
            response_type = response_data.get("type")
            logger.info(f"OpenAI response to session.update: {response_type}")

            if response_type == "error":
                error_info = response_data.get("error", {})
                raise RuntimeError(f"OpenAI session initialization failed: {error_info}")
        except Exception as e:
            logger.error(f"Failed to receive session.update confirmation: {type(e).__name__}: {str(e)}")
            raise

    async def send_audio_chunk(self, chunk_base64: str) -> None:
        if not self._session:
            raise RuntimeError("Realtime session is not connected")
        message = {
            "type": "input_audio_buffer.append",
            "audio": chunk_base64,
        }
        logger.debug(f"Sending audio chunk to OpenAI ({len(chunk_base64)} bytes)")
        await self._session.send(json.dumps(message))

    async def commit_audio(self) -> None:
        if not self._session:
            raise RuntimeError("Realtime session is not connected")
        logger.info("Committing audio buffer to OpenAI")
        await self._session.send(json.dumps({"type": "input_audio_buffer.commit"}))

    async def listen(self) -> AsyncIterator[Dict[str, Any]]:
        if not self._session:
            raise RuntimeError("Realtime session is not connected")
        logger.info("Starting to listen for OpenAI events...")
        try:
            async for raw in self._session:
                event = json.loads(raw)
                event_type = event.get("type", "unknown")
                logger.debug(f"Received OpenAI event: {event_type}")
                yield event
        except Exception as e:
            logger.error(f"Error in OpenAI event stream: {type(e).__name__}: {str(e)}", exc_info=True)
            raise

    @staticmethod
    def decode_audio_base64(data: str) -> bytes:
        return base64.b64decode(data)


def extract_transcript(event: Dict[str, Any]) -> Optional[str]:
    """Pull transcript text from a realtime event payload."""

    if event.get("type") == "conversation.item.input_audio_transcription.delta":
        delta = event.get("delta")
        if not delta:
            return None
        # Delta can be a string or a dict - handle both
        if isinstance(delta, str):
            return delta
        elif isinstance(delta, dict):
            return delta.get("text") or delta.get("transcript")
        return str(delta)
    if event.get("type") == "conversation.item.input_audio_transcription.completed":
        transcript = event.get("transcript")
        # Transcript can be a string or a dict - handle both
        if isinstance(transcript, str):
            return transcript
        elif isinstance(transcript, dict):
            return transcript.get("text") or transcript.get("transcript")
        return str(transcript) if transcript else None
    return None


__all__ = [
    "OpenAIRealtimeClient",
    "SessionState",
    "WordResult",
    "extract_transcript",
]
