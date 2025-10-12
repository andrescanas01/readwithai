"""Utilities for processing transcription results."""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any, AsyncIterator, Dict, Optional

import websockets

from .config import Settings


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
        self._session: Optional[websockets.WebSocketClientProtocol] = None

    async def __aenter__(self) -> "OpenAIRealtimeClient":
        await self.connect()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        if self._session and not self._session.closed:
            await self._session.close()

    async def connect(self) -> None:
        headers = {
            "Authorization": f"Bearer {self._settings.openai_api_key}",
            "OpenAI-Beta": "realtime=v1",
        }
        self._session = await websockets.connect(
            "wss://api.openai.com/v1/realtime?model=gpt-4o-realtime-preview", extra_headers=headers
        )
        await self._initialize_transcription()

    async def _initialize_transcription(self) -> None:
        assert self._session is not None
        payload = {
            "type": "session.update",
            "session": {
                "type": "realtime.transcription_session",
                "input_audio_format": "pcm16",
                "input_audio_transcription": {
                    "model": self._settings.transcription_model,
                    "language": "en",
                },
                "turn_detection": {"type": "server_vad"},
                "input_audio_noise_reduction": {"type": "near_field"},
            },
        }
        await self._session.send(json.dumps(payload))

    async def send_audio_chunk(self, chunk_base64: str) -> None:
        if not self._session:
            raise RuntimeError("Realtime session is not connected")
        message = {
            "type": "conversation.input_audio_buffer.append",
            "audio": chunk_base64,
        }
        await self._session.send(json.dumps(message))

    async def commit_audio(self) -> None:
        if not self._session:
            raise RuntimeError("Realtime session is not connected")
        await self._session.send(json.dumps({"type": "conversation.input_audio_buffer.commit"}))

    async def listen(self) -> AsyncIterator[Dict[str, Any]]:
        if not self._session:
            raise RuntimeError("Realtime session is not connected")
        async for raw in self._session:
            yield json.loads(raw)

    @staticmethod
    def decode_audio_base64(data: str) -> bytes:
        return base64.b64decode(data)


def extract_transcript(event: Dict[str, Any]) -> Optional[str]:
    """Pull transcript text from a realtime event payload."""

    if event.get("type") == "conversation.item.input_audio_transcription.delta":
        delta = event.get("delta")
        if not delta:
            return None
        return delta.get("text") or delta.get("transcript")
    if event.get("type") == "conversation.item.input_audio_transcription.completed":
        transcript = event.get("transcript")
        if isinstance(transcript, dict):
            return transcript.get("text") or transcript.get("transcript")
        return transcript
    return None


__all__ = [
    "OpenAIRealtimeClient",
    "SessionState",
    "WordResult",
    "extract_transcript",
]
