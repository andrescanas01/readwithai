"""OpenAI Realtime API tutoring provider.

Implements the RealtimeTutorProvider interface using OpenAI's Realtime API
for bidirectional audio streaming with native voice synthesis.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import struct
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, TYPE_CHECKING

try:
    import websockets
    from websockets.client import WebSocketClientProtocol
    WEBSOCKETS_AVAILABLE = True
except ImportError:
    WEBSOCKETS_AVAILABLE = False
    WebSocketClientProtocol = Any  # type: ignore

from .base import (
    RealtimeSessionState,
    RealtimeTutorProvider,
    TutoringContext,
    AudioOutputCallback,
    AudioDoneCallback,
    TranscriptCallback,
    ToolCallCallback,
    SessionEndCallback,
)
from ..tutor_tools import get_tools_for_openai_realtime

if TYPE_CHECKING:
    from ..config import Settings

logger = logging.getLogger(__name__)


def resample_16k_to_24k(audio_16k: bytes) -> bytes:
    """Resample 16kHz PCM16 to 24kHz PCM16 using linear interpolation.

    OpenAI Realtime API requires 24kHz audio, but our client captures at 16kHz.
    This function upsamples the audio using linear interpolation.
    Uses numpy for faster vectorized operations when available.

    Args:
        audio_16k: PCM16 audio bytes at 16kHz sample rate

    Returns:
        PCM16 audio bytes at 24kHz sample rate
    """
    if len(audio_16k) < 2:
        return audio_16k

    num_samples = len(audio_16k) // 2
    ratio = 24000 / 16000  # 1.5

    try:
        import numpy as np
        # Fast numpy-based resampling (vectorized)
        samples = np.frombuffer(audio_16k, dtype=np.int16)
        new_len = int(len(samples) * ratio)
        indices = np.arange(new_len) / ratio
        idx_floor = indices.astype(np.int32)
        idx_ceil = np.minimum(idx_floor + 1, len(samples) - 1)
        frac = indices - idx_floor
        resampled = samples[idx_floor] * (1 - frac) + samples[idx_ceil] * frac
        resampled = np.clip(resampled, -32768, 32767).astype(np.int16)
        return resampled.tobytes()
    except ImportError:
        # Fallback to pure Python implementation
        samples = struct.unpack(f"<{num_samples}h", audio_16k)
        new_len = int(len(samples) * ratio)
        resampled = []

        for i in range(new_len):
            src_idx = i / ratio
            idx_floor = int(src_idx)
            idx_ceil = min(idx_floor + 1, len(samples) - 1)
            frac = src_idx - idx_floor

            # Linear interpolation between adjacent samples
            sample = samples[idx_floor] * (1 - frac) + samples[idx_ceil] * frac
            # Clamp to 16-bit range
            sample = max(-32768, min(32767, int(sample)))
            resampled.append(sample)

        return struct.pack(f"<{len(resampled)}h", *resampled)


@dataclass
class OpenAITutoringSession:
    """Manages a single OpenAI Realtime API tutoring session."""

    session_id: str
    context: TutoringContext
    settings: "Settings"

    # Callbacks
    on_audio_output: Optional[AudioOutputCallback] = None
    on_audio_done: Optional[AudioDoneCallback] = None
    on_transcript: Optional[TranscriptCallback] = None
    on_tool_call: Optional[ToolCallCallback] = None
    on_session_end: Optional[SessionEndCallback] = None

    # State
    state: RealtimeSessionState = RealtimeSessionState.INITIALIZING
    ws: Optional[WebSocketClientProtocol] = None
    started_at: float = field(default_factory=time.time)
    turn_count: int = 0
    last_child_transcript: str = ""

    # Audio state tracking (for echo prevention)
    is_model_speaking: bool = True
    model_speech_ended_at: float = 0.0
    audio_was_sent_this_response: bool = False

    # Post-speech cooldown: Ignore transcripts for 1s after tutor speaks
    # This prevents echo/noise from triggering responses
    last_response_ended_at: float = 0.0
    POST_SPEECH_COOLDOWN_SECONDS: float = 1.0

    # Initial audio context (child's last attempt at the word)
    # This is sent at session start to give the tutor context
    initial_audio_bytes: Optional[bytes] = None

    # Internal
    _receive_task: Optional[asyncio.Task] = None
    _function_call_buffer: Dict[str, str] = field(default_factory=dict)

    @property
    def max_duration_seconds(self) -> float:
        return self.settings.realtime_max_duration_seconds

    @property
    def max_turns(self) -> int:
        return self.settings.realtime_max_turns

    async def start(self) -> bool:
        """Connect to OpenAI Realtime API and initialize session."""
        if not WEBSOCKETS_AVAILABLE:
            logger.error("REALTIME SESSION: websockets library not installed")
            self.state = RealtimeSessionState.ERROR
            return False

        try:
            url = "wss://api.openai.com/v1/realtime?model=gpt-realtime"
            headers = {
                "Authorization": f"Bearer {self.settings.openai_api_key}",
                "OpenAI-Beta": "realtime=v1",
            }

            self.ws = await websockets.connect(url, additional_headers=headers)
            self.state = RealtimeSessionState.CONNECTED
            logger.info(f"REALTIME SESSION {self.session_id}: WebSocket connected")

            await self._configure_session()
            self._receive_task = asyncio.create_task(self._receive_loop())
            await self._send_initial_prompt()

            self.state = RealtimeSessionState.TUTORING
            return True

        except Exception as e:
            logger.error(f"REALTIME SESSION {self.session_id}: Failed to start: {e}")
            self.state = RealtimeSessionState.ERROR
            return False

    async def _configure_session(self) -> None:
        """Send session configuration to Realtime API."""
        # CONTROLLED VAD: Manual response generation to prevent rapid-fire
        # - create_response: False = only respond to MEANINGFUL child input
        # - silence_duration_ms: 1200 = give children time to sound out words
        turn_detection = {
            "type": "server_vad",
            "threshold": 0.5,
            "silence_duration_ms": 1200,  # Give children time to sound out words
            "prefix_padding_ms": 300,
            "create_response": False,  # Manual control - only respond to meaningful input
            "interrupt_response": True,
        }

        config = {
            "type": "session.update",
            "session": {
                "modalities": ["audio", "text"],
                "instructions": self.context.to_system_prompt(),
                "voice": "coral",
                "input_audio_format": "pcm16",
                "output_audio_format": "pcm16",
                "input_audio_transcription": {"model": "whisper-1"},
                "input_audio_noise_reduction": {"type": "near_field"},  # Improve children's audio quality
                "turn_detection": turn_detection,
                "tools": self._get_tools(),
                "tool_choice": "auto",
                "temperature": 0.7,
                "max_response_output_tokens": 1024,
            }
        }

        logger.info(f"REALTIME {self.session_id}: Using Server VAD with manual response control")
        await self._send(config)

    def _get_tools(self) -> List[Dict[str, Any]]:
        """Get tools for the Realtime API from shared definitions.

        Tools are ordered by transfer priority - prefer teaching patterns over sounding out.
        """
        return get_tools_for_openai_realtime(include_session_control=True)

    async def _send_initial_prompt(self) -> None:
        """Send initial prompt to start tutoring conversation.

        Flow:
        1. Clear any lingering audio buffer (fresh start)
        2. Trigger the tutor's first response (greeting/instruction)

        NOTE: We intentionally DON'T send the initial audio (child's last attempt)
        because committing it creates a "phantom turn" - it gets transcribed as
        gibberish ('a u u u u...') and triggers an unwanted response. The system
        prompt already contains context about attempts, which is sufficient.
        """
        # Clear buffer for fresh start
        await self._send({"type": "input_audio_buffer.clear"})
        logger.info(f"REALTIME {self.session_id}: Cleared input buffer for fresh session")

        # Log if we had initial audio (but we're intentionally not using it)
        if self.initial_audio_bytes and len(self.initial_audio_bytes) > 0:
            duration_ms = len(self.initial_audio_bytes) // 2 / 16000 * 1000
            logger.info(f"REALTIME {self.session_id}: Skipping initial audio ({duration_ms:.0f}ms) to prevent phantom turn")

        # Trigger tutor's initial response (greeting/instruction)
        await self._send({
            "type": "response.create",
            "response": {"modalities": ["audio", "text"]}
        })

    async def send_audio(self, audio_bytes: bytes) -> None:
        """Send audio chunk from child to Realtime API."""
        logger.debug(
            f"REALTIME {self.session_id}: send_audio - "
            f"state={self.state.value}, is_speaking={self.is_model_speaking}"
        )

        if self.state not in (RealtimeSessionState.TUTORING, RealtimeSessionState.AWAITING_RESPONSE):
            return

        if self.is_model_speaking:
            return

        echo_tail_seconds = 0.3
        time_since_speech_ended = time.time() - self.model_speech_ended_at
        if self.model_speech_ended_at > 0 and time_since_speech_ended < echo_tail_seconds:
            return

        audio_24k = resample_16k_to_24k(audio_bytes)
        audio_b64 = base64.b64encode(audio_24k).decode("ascii")
        await self._send({
            "type": "input_audio_buffer.append",
            "audio": audio_b64
        })

    async def _receive_loop(self) -> None:
        """Process incoming messages from Realtime API."""
        try:
            async for message in self.ws:
                if self.state in (RealtimeSessionState.CLOSING, RealtimeSessionState.CLOSED):
                    break

                event = json.loads(message)
                await self._handle_event(event)

                # Speaking-aware timeout: don't cut off mid-sentence
                elapsed = time.time() - self.started_at
                if elapsed > self.max_duration_seconds:
                    if self.is_model_speaking:
                        # Grace period: let model finish speaking (max 10 extra seconds)
                        grace_limit = self.max_duration_seconds + 10
                        if elapsed > grace_limit:
                            logger.warning(f"OPENAI {self.session_id}: Force timeout after grace period")
                            await self.end(success=False, reason="timeout")
                            break
                        # else: let model finish speaking
                    else:
                        await self.end(success=False, reason="timeout")
                        break

        except Exception as e:
            if "ConnectionClosed" in type(e).__name__:
                logger.info(f"REALTIME SESSION {self.session_id}: Connection closed")
            else:
                logger.error(f"REALTIME SESSION {self.session_id}: Receive error: {e}")
                self.state = RealtimeSessionState.ERROR

    async def _handle_event(self, event: Dict[str, Any]) -> None:
        """Handle a single event from Realtime API."""
        event_type = event.get("type", "")

        # Error handling
        if event_type == "error":
            error_data = event.get("error", {})
            error_type = error_data.get("type", "unknown")
            error_code = error_data.get("code", "unknown")
            logger.error(f"REALTIME {self.session_id}: API Error - {error_type}:{error_code}")
            if error_type in ("invalid_request_error", "server_error", "rate_limit_error"):
                await self.end(success=False, reason=f"api_error:{error_code}")
            return

        # Response created
        if event_type == "response.created":
            if self.turn_count == 0:
                self.is_model_speaking = True
            self.audio_was_sent_this_response = False

        # Audio output
        elif event_type == "response.audio.delta":
            audio_b64 = event.get("delta", "")
            if audio_b64:
                if not self.is_model_speaking:
                    self.is_model_speaking = True
                self.audio_was_sent_this_response = True
                if self.on_audio_output:
                    audio_bytes = base64.b64decode(audio_b64)
                    self.on_audio_output(audio_bytes)

        elif event_type == "response.audio.done":
            self.is_model_speaking = False
            self.model_speech_ended_at = time.time()
            if self.on_audio_done:
                self.on_audio_done()

        # Response cancelled
        elif event_type == "response.cancelled":
            self.is_model_speaking = False
            if self.audio_was_sent_this_response:
                self.model_speech_ended_at = time.time()
            else:
                self.model_speech_ended_at = 0.0

        # Transcription - with filtering and manual response control
        # Only respond to MEANINGFUL child input, not noise/echo/gibberish
        elif event_type == "conversation.item.input_audio_transcription.completed":
            transcript = event.get("transcript", "").strip()

            # FILTER 1: Skip empty/meaningless transcripts (need >=2 alphanumeric chars)
            alphanumeric_only = "".join(c for c in transcript if c.isalnum())
            if len(alphanumeric_only) < 2:
                logger.debug(f"REALTIME {self.session_id}: Ignoring empty/meaningless transcript: '{transcript}'")
                return  # Don't count as turn, don't respond

            # FILTER 2: Post-speech cooldown - ignore transcripts from echo/noise
            time_since_response = time.time() - self.last_response_ended_at
            if self.last_response_ended_at > 0 and time_since_response < self.POST_SPEECH_COOLDOWN_SECONDS:
                logger.debug(f"REALTIME {self.session_id}: Ignoring transcript during cooldown ({time_since_response:.2f}s): '{transcript}'")
                return  # Still in cooldown period

            # This is a MEANINGFUL transcript - process it
            self.last_child_transcript = transcript
            self.turn_count += 1
            logger.info(f"REALTIME {self.session_id}: Child said (turn {self.turn_count}): '{transcript}'")

            if self.on_transcript:
                self.on_transcript(transcript, True)

            # Check for session end conditions
            if self._check_word_correct(transcript):
                await self.end(success=True, reason="word_correct")
            elif self._check_skip_command(transcript):
                await self.end(success=False, reason="child_skip")
            elif self.turn_count >= self.max_turns:
                await self.end(success=False, reason="max_turns")
            else:
                # Manually trigger response for meaningful input
                logger.info(f"REALTIME {self.session_id}: Triggering tutor response for meaningful input")
                await self._send({
                    "type": "response.create",
                    "response": {"modalities": ["audio", "text"]}
                })

        # Function calls
        elif event_type == "response.function_call_arguments.delta":
            call_id = event.get("call_id", "")
            delta = event.get("delta", "")
            self._function_call_buffer[call_id] = self._function_call_buffer.get(call_id, "") + delta

        elif event_type == "response.function_call_arguments.done":
            call_id = event.get("call_id", "")
            name = event.get("name", "")
            args_str = self._function_call_buffer.pop(call_id, "{}")

            try:
                args = json.loads(args_str)
            except json.JSONDecodeError:
                args = {}

            await self._handle_tool_call(name, args, call_id)

        # Response done
        elif event_type == "response.done":
            response_obj = event.get("response", {})
            status = response_obj.get("status", "unknown")

            if status == "cancelled" and self.turn_count == 0:
                await self._send({"type": "input_audio_buffer.clear"})
                await self._send({
                    "type": "response.create",
                    "response": {"modalities": ["audio", "text"]}
                })
                self.is_model_speaking = True
                return

            self.is_model_speaking = False
            self.last_response_ended_at = time.time()  # Start cooldown period
            await self._send({"type": "input_audio_buffer.clear"})

            if status == "completed" or not self.audio_was_sent_this_response:
                self.model_speech_ended_at = 0.0

            self.state = RealtimeSessionState.AWAITING_RESPONSE
            logger.debug(f"REALTIME {self.session_id}: Response done, cooldown started")

    async def _handle_tool_call(self, name: str, args: Dict[str, Any], call_id: str) -> None:
        """Handle tool call from Realtime API."""
        logger.info(f"REALTIME SESSION {self.session_id}: Tool call {name}({args})")

        if name == "end_tutoring_session":
            success = args.get("success", False)
            reason = args.get("reason", "tutor_decision")
            await self.end(success=success, reason=reason)
            return

        if self.on_tool_call:
            args["word"] = self.context.word
            self.on_tool_call(name, args)

        # Build a rich tool response that tells the model exactly what to vocalize.
        # Without this, the model sees only "displayed_to_child" and skips reading
        # the card content aloud, leaving the child with a silent visual.
        tool_output = self._build_tool_vocalization_output(name, args)

        await self._send({
            "type": "conversation.item.create",
            "item": {
                "type": "function_call_output",
                "call_id": call_id,
                "output": json.dumps(tool_output)
            }
        })

        await self._send({
            "type": "response.create",
            "response": {"modalities": ["audio", "text"]}
        })

    def _build_tool_vocalization_output(self, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        """Build tool response with explicit vocalization instructions.

        The model uses this output to decide what to say next. By including
        the card content and vocalization cues, we ensure the model reads
        aloud what the child sees on screen.
        """
        word = args.get("word", self.context.word)

        if name == "model_blending_assist":
            segments = args.get("segments", [])
            sounds = " ... ".join(f'"{s}"' for s in segments)
            return {
                "status": "displayed_to_child",
                "card_shows": f"Segments: {' | '.join(segments)} → {word}",
                "you_must_vocalize": (
                    f"Say each segment sound SLOWLY and CLEARLY with a pause between each: {sounds}. "
                    f"Then blend them together into \"{word}\". "
                    "Do NOT skip any segment. The child is reading along with the card."
                ),
            }

        if name == "prompt_phonetic_sound":
            grapheme = args.get("grapheme", "")
            sound_label = args.get("sound_label", grapheme)
            say_this = args.get("say_this", "")
            return {
                "status": "displayed_to_child",
                "card_shows": f"Highlighted letters: \"{grapheme}\" making the sound \"{sound_label}\"",
                "you_must_vocalize": (
                    f"Say the sound \"{sound_label}\" clearly. "
                    f"{say_this} "
                    f"Then say the full word \"{word}\"."
                ),
            }

        if name == "prompt_decoding_strategy":
            strategy = args.get("strategy", "")
            explanation = args.get("explanation", "")
            pattern = args.get("pattern_highlight", "")
            return {
                "status": "displayed_to_child",
                "card_shows": f"Rule: {strategy}" + (f" — pattern: \"{pattern}\"" if pattern else ""),
                "you_must_vocalize": (
                    f"Explain the rule simply: {explanation} "
                    f"Then demonstrate by saying the word \"{word}\" clearly."
                ),
            }

        if name == "teach_by_analogy":
            known = args.get("known_word", "")
            target = args.get("target_word", word)
            pattern = args.get("shared_pattern", "")
            return {
                "status": "displayed_to_child",
                "card_shows": f"\"{known}\" → \"{target}\" (shared pattern: {pattern})",
                "you_must_vocalize": (
                    f"Say the known word \"{known}\" first, then point out the shared pattern \"{pattern}\", "
                    f"then say the target word \"{target}\". "
                    "Help the child hear how they sound alike."
                ),
            }

        if name == "teach_word_family":
            pattern = args.get("family_pattern", "")
            examples = args.get("family_examples", [])
            examples_str = ", ".join(f'"{e}"' for e in examples)
            return {
                "status": "displayed_to_child",
                "card_shows": f"Word family: {pattern} — examples: {', '.join(examples)}",
                "you_must_vocalize": (
                    f"Say each family word clearly: {examples_str}. "
                    f"Point out the shared \"{pattern}\" sound in each. "
                    f"Then say the target word \"{word}\"."
                ),
            }

        if name == "routine_morpheme_breakdown":
            prefix = args.get("prefix", "")
            root = args.get("root", "")
            suffix = args.get("suffix", "")
            parts = [p for p in [prefix, root, suffix] if p]
            return {
                "status": "displayed_to_child",
                "card_shows": f"Word parts: {' + '.join(parts)} = {word}",
                "you_must_vocalize": (
                    f"Say each word part clearly: {' ... '.join(f'\"{p}\"' for p in parts)}. "
                    f"Then put them together: \"{word}\"."
                ),
            }

        if name == "supply_word_model":
            return {
                "status": "displayed_to_child",
                "you_must_vocalize": f"Say the word \"{word}\" clearly and slowly for the child.",
            }

        # Default for any other tool (e.g. cue_visual_attention)
        return {"status": "displayed_to_child"}

    def _check_word_correct(self, transcript: str) -> bool:
        """Check if child said the target word correctly."""
        from difflib import SequenceMatcher

        transcript_clean = "".join(c for c in transcript.lower() if c.isalnum())
        target_clean = "".join(c for c in self.context.word.lower() if c.isalnum())

        if not transcript_clean or not target_clean:
            return False

        if transcript_clean == target_clean:
            return True

        similarity = SequenceMatcher(None, transcript_clean, target_clean).ratio()
        return similarity >= 0.85

    def _check_skip_command(self, transcript: str) -> bool:
        """Check if child asked to skip."""
        skip_phrases = ["skip", "help me", "i give up", "tell me", "what is it"]
        transcript_lower = transcript.lower()
        return any(phrase in transcript_lower for phrase in skip_phrases)

    async def end(self, success: bool, reason: str) -> None:
        """End the tutoring session."""
        if self.state in (RealtimeSessionState.CLOSING, RealtimeSessionState.CLOSED):
            return

        self.state = RealtimeSessionState.CLOSING
        logger.info(f"REALTIME SESSION {self.session_id}: Ending - success={success}, reason={reason}")

        if self.ws:
            try:
                await self._send({"type": "response.cancel"})
            except Exception:
                pass

        if self.on_session_end:
            self.on_session_end(success, reason)

        if self.ws:
            try:
                await self.ws.close()
            except Exception:
                pass

        if self._receive_task:
            self._receive_task.cancel()

        self.state = RealtimeSessionState.CLOSED

    async def _send(self, data: Dict[str, Any]) -> None:
        """Send JSON message to Realtime API."""
        if self.state in (RealtimeSessionState.CLOSING, RealtimeSessionState.CLOSED):
            return

        if self.ws:
            try:
                await self.ws.send(json.dumps(data))
            except Exception as e:
                logger.warning(f"REALTIME {self.session_id}: Send failed: {e}")


class OpenAIRealtimeTutorProvider(RealtimeTutorProvider):
    """OpenAI Realtime API implementation of RealtimeTutorProvider."""

    def __init__(self, settings: "Settings"):
        self.settings = settings
        self.active_session: Optional[OpenAITutoringSession] = None

    @property
    def is_active(self) -> bool:
        """Check if a tutoring session is currently active."""
        return self.active_session is not None and self.active_session.state not in (
            RealtimeSessionState.CLOSED,
            RealtimeSessionState.ERROR
        )

    async def start_session(
        self,
        context: TutoringContext,
        on_audio_output: AudioOutputCallback,
        on_audio_done: AudioDoneCallback,
        on_transcript: TranscriptCallback,
        on_tool_call: ToolCallCallback,
        on_session_end: SessionEndCallback,
        initial_audio_bytes: Optional[bytes] = None,
    ) -> bool:
        """Start a new Realtime tutoring session.

        Args:
            context: Tutoring context with word, attempts, etc.
            on_audio_output: Callback for audio output
            on_audio_done: Callback when audio finishes
            on_transcript: Callback for transcription
            on_tool_call: Callback for tool calls
            on_session_end: Callback when session ends
            initial_audio_bytes: Optional PCM16 audio at 16kHz of the child's
                last attempt at the word. This gives the tutor context about
                what sounds the child is struggling with.

        Returns:
            True if session started successfully.
        """
        if self.active_session:
            await self.active_session.end(success=False, reason="new_session")

        session_id = f"openai_{uuid.uuid4().hex[:8]}"
        self.active_session = OpenAITutoringSession(
            session_id=session_id,
            context=context,
            settings=self.settings,
            on_audio_output=on_audio_output,
            on_audio_done=on_audio_done,
            on_transcript=on_transcript,
            on_tool_call=on_tool_call,
            on_session_end=on_session_end,
            initial_audio_bytes=initial_audio_bytes,
        )

        return await self.active_session.start()

    async def send_audio(self, audio_bytes: bytes) -> None:
        """Forward audio to active session."""
        if self.active_session:
            await self.active_session.send_audio(audio_bytes)

    async def end_session(self, reason: str = "manual") -> None:
        """End the active session."""
        if self.active_session:
            await self.active_session.end(success=False, reason=reason)
            self.active_session = None

    async def interrupt_for_asr_success(self) -> None:
        """Interrupt the session because ASR detected correct word."""
        if self.active_session:
            logger.info("REALTIME: ASR-triggered interrupt for correct word")
            await self.active_session.end(success=True, reason="asr_detected_correct")
            self.active_session = None


__all__ = [
    "OpenAIRealtimeTutorProvider",
    "OpenAITutoringSession",
    "resample_16k_to_24k",
]
