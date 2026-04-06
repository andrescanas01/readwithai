"""Utilities for processing transcription results."""

from __future__ import annotations

import base64
import json
import logging
import time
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
    error_type: Optional[str] = None  # "Visual", "Phonological", "Semantic", "None"


@dataclass
class SessionState:
    story_id: str
    words: list[str]
    current_index: int = 0
    # Map word index to number of attempts
    word_attempts: Dict[int, int] = field(default_factory=dict)
    last_activity_time: float = field(default_factory=time.time)
    # ASR debouncing: track last incorrect attempt to avoid counting rapid duplicates
    _last_incorrect_word: Optional[str] = None
    _last_incorrect_time: float = 0.0
    _last_incorrect_word_index: int = -1
    # Debounce window in seconds - same word within this window won't increment attempts
    DEBOUNCE_WINDOW: float = field(default=1.5, repr=False)
    # Extended debounce during active tutoring (sounding out)
    # Children making phonetic attempts like "kuh... kuh-at... cat" should count as one process
    ACTIVE_DEBOUNCE_WINDOW: float = field(default=3.0, repr=False)

    def expected_word(self) -> str:
        return self.words[self.current_index] if self.current_index < len(self.words) else ""

    def _is_debounced_duplicate(self, transcript_word: str, in_active_episode: bool = False) -> bool:
        """Check if this is a duplicate of a recent incorrect attempt (ASR debouncing).

        Args:
            transcript_word: The word transcribed by ASR
            in_active_episode: Whether child is currently in active tutoring episode
                              (uses longer debounce window when sounding out)
        """
        now = time.time()
        normalized_word = transcript_word.lower().strip()

        # Use longer window during active tutoring episodes
        # Children sounding out words naturally produce multiple phonetic attempts quickly
        # "kuh... kuh-at... cat" should count as one sounding-out process, not 2-3 failed attempts
        window = self.ACTIVE_DEBOUNCE_WINDOW if in_active_episode else self.DEBOUNCE_WINDOW

        # Check if same word, same word_index, within debounce window
        is_duplicate = (
            self._last_incorrect_word is not None
            and self._last_incorrect_word.lower().strip() == normalized_word
            and self._last_incorrect_word_index == self.current_index
            and (now - self._last_incorrect_time) < window
        )

        return is_duplicate

    def _record_incorrect_attempt(self, transcript_word: str) -> None:
        """Record this incorrect attempt for debouncing purposes."""
        self._last_incorrect_word = transcript_word
        self._last_incorrect_time = time.time()
        self._last_incorrect_word_index = self.current_index

    def register_attempt(self, transcript_word: str, in_active_episode: bool = False) -> WordResult:
        """Register a reading attempt and determine if it's correct.

        Args:
            transcript_word: The word transcribed by ASR
            in_active_episode: Whether child is currently in active tutoring episode
                              (uses longer debounce window when sounding out)
        """
        self.last_activity_time = time.time()
        expected = self.expected_word()
        if not expected:
            return WordResult(word=transcript_word, correct=False, similarity=0.0, expected="", error_type="None")

        expected_stripped = "".join(c for c in expected.lower() if c.isalnum() or c == "'")
        transcript_stripped = "".join(c for c in transcript_word.lower() if c.isalnum() or c == "'")
        similarity = SequenceMatcher(None, expected_stripped, transcript_stripped).ratio()
        correct = similarity >= 0.85

        # Increment attempts for the current word index (with debouncing)
        if not correct:
            # Check if this is a debounced duplicate (use longer window during tutoring)
            if self._is_debounced_duplicate(transcript_word, in_active_episode):
                logger.debug(f"ATTEMPT: debounced word_index={self.current_index}, "
                            f"expected='{expected}', spoken='{transcript_word}', in_episode={in_active_episode}")
            else:
                old_count = self.word_attempts.get(self.current_index, 0)
                self.word_attempts[self.current_index] = old_count + 1
                logger.info(f"ATTEMPT TRACKING: word_index={self.current_index}, expected='{expected}', "
                           f"spoken='{transcript_word}', attempts: {old_count} -> {self.word_attempts[self.current_index]}")

            # Always record for debouncing (even if debounced, to extend the window)
            self._record_incorrect_attempt(transcript_word)

        error_type = "None"
        if not correct:
            # Basic heuristic for error type (can be refined later)
            if similarity > 0.6:
                error_type = "Phonological"
            elif similarity > 0.3:
                error_type = "Visual"
            else:
                error_type = "Semantic" # or unknown

        if correct and self.current_index < len(self.words):
            old_index = self.current_index
            self.current_index += 1
            # Clear debounce state when moving to a new word
            self._last_incorrect_word = None
            self._last_incorrect_time = 0.0
            self._last_incorrect_word_index = -1
            logger.info(f"ATTEMPT TRACKING: word_index advanced from {old_index} to {self.current_index}, "
                       f"word_attempts state: {dict(self.word_attempts)}")

        return WordResult(
            word=transcript_word,
            correct=correct,
            similarity=similarity,
            expected=expected,
            error_type=error_type
        )
    
    def get_attempts_for_current(self) -> int:
        attempts = self.word_attempts.get(self.current_index, 0)
        logger.debug(f"ATTEMPT: get_attempts word_index={self.current_index}, attempts={attempts}")
        return attempts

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
                "wss://api.openai.com/v1/realtime?model=gpt-realtime",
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
