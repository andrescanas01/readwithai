"""OpenAI Realtime API tutoring session manager.

Isolated tutoring mode that activates when a child struggles on a word.
Provides natural conversational tutoring via bidirectional audio streaming.

This is an EXPERIMENTAL feature behind the ENABLE_REALTIME_TUTORING flag.
When disabled (default), the system uses the standard LLM + TTS pipeline.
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
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Tuple, TYPE_CHECKING

try:
    import websockets
    from websockets.client import WebSocketClientProtocol
    WEBSOCKETS_AVAILABLE = True
except ImportError:
    WEBSOCKETS_AVAILABLE = False
    WebSocketClientProtocol = Any  # type: ignore

from .config import Settings

if TYPE_CHECKING:
    from .azure_pronunciation import WordAssessment

logger = logging.getLogger(__name__)


def resample_16k_to_24k(audio_16k: bytes) -> bytes:
    """Resample 16kHz PCM16 to 24kHz PCM16 using linear interpolation.

    OpenAI Realtime API requires 24kHz audio, but our client captures at 16kHz.
    This function upsamples the audio using linear interpolation.

    Args:
        audio_16k: PCM16 audio bytes at 16kHz sample rate

    Returns:
        PCM16 audio bytes at 24kHz sample rate
    """
    if len(audio_16k) < 2:
        return audio_16k

    # Convert bytes to samples (16-bit signed, little-endian)
    num_samples = len(audio_16k) // 2
    samples = struct.unpack(f"<{num_samples}h", audio_16k)

    # Resample 16kHz -> 24kHz (ratio 1.5)
    ratio = 24000 / 16000  # 1.5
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


class RealtimeSessionState(Enum):
    """State machine for Realtime tutoring session."""
    INITIALIZING = "initializing"
    CONNECTED = "connected"
    TUTORING = "tutoring"
    AWAITING_RESPONSE = "awaiting_response"
    CLOSING = "closing"
    CLOSED = "closed"
    ERROR = "error"


@dataclass
class TutoringContext:
    """Context injected into Realtime API session."""
    word: str
    word_index: int
    attempts: int
    azure_insights: Optional["WordAssessment"] = None
    phoneme_history_summary: Optional[str] = None
    tools_already_tried: List[str] = field(default_factory=list)
    story_title: str = ""
    story_context: str = ""

    def to_system_prompt(self) -> str:
        """Generate system prompt for Realtime API session."""
        weak_phonemes = ""
        if self.azure_insights and self.azure_insights.weak_phonemes:
            weak_phonemes = ", ".join(
                f"'{p.phoneme}' ({p.accuracy_score:.0f}%)"
                for p in self.azure_insights.weak_phonemes
            )

        return f"""You are Spark, a warm and patient reading tutor helping a child (ages 6-9) learn to read.

CURRENT WORD: "{self.word}"
ATTEMPTS SO FAR: {self.attempts}
{f'WEAK SOUNDS (from pronunciation analysis): {weak_phonemes}' if weak_phonemes else ''}
{f'CHRONIC PATTERNS: {self.phoneme_history_summary}' if self.phoneme_history_summary else ''}
{f'TOOLS ALREADY TRIED: {", ".join(self.tools_already_tried)}' if self.tools_already_tried else ''}

YOUR GOAL: Help the child read "{self.word}" correctly through natural conversation.

RULES:
1. Keep responses SHORT (1-2 sentences max) - children have short attention spans
2. Be WARM and ENCOURAGING - celebrate effort, not just success
3. Target the SPECIFIC weak sounds if known
4. Use PHONETIC spellings when demonstrating sounds (say "buh" not "b")
5. If the child says "skip" or "help me", give them the word and end
6. NEVER make the child feel bad for struggling

VISUAL CUES - MANDATORY:
You MUST use visual tools to supplement your speech. Children learn best with BOTH audio AND visual support.
- ALWAYS start by calling cue_visual_attention(style="pulse") to draw eyes to the word
- When teaching a specific sound, call prompt_phonetic_sound to highlight the letters
- When blending, call model_blending_assist to show segments on screen
- NEVER speak about a sound without also highlighting it visually

CONVERSATION FLOW:
1. Call cue_visual_attention(style="pulse") FIRST to focus attention
2. Speak brief encouragement + one focused hint
3. If targeting a sound, call prompt_phonetic_sound with the grapheme
4. Listen to their attempt
5. Acknowledge what they got right, guide what needs work
6. Repeat until success or max 5 exchanges

TOOLS:
- cue_visual_attention: Highlight the word on screen (ALWAYS use this first!)
- prompt_phonetic_sound: Focus on a specific sound with visual highlight
- model_blending_assist: Sound out the word in segments with visual display
- supply_word_model: Give them the word (last resort)
- end_tutoring_session: End session AND advance to next word if successful

ENDING THE SESSION:
When you hear the child say "{self.word}" correctly (even approximately), you MUST:
1. Celebrate briefly ("Yes! Great job!")
2. Call end_tutoring_session(success=true, reason="word_correct")

This tool call is what advances them to the next word - don't just celebrate verbally, USE THE TOOL!

If child says "skip" or "help me": call end_tutoring_session(success=false, reason="child_skip")"""


@dataclass
class RealtimeTutoringSession:
    """Manages a single Realtime API tutoring session."""

    session_id: str
    context: TutoringContext
    settings: Settings

    # Callbacks
    on_audio_output: Optional[Callable[[bytes], None]] = None
    on_audio_done: Optional[Callable[[], None]] = None  # Called when tutor finishes speaking
    on_transcript: Optional[Callable[[str, bool], None]] = None  # (text, is_final)
    on_tool_call: Optional[Callable[[str, Dict[str, Any]], None]] = None
    on_session_end: Optional[Callable[[bool, str], None]] = None  # (success, reason)

    # State
    state: RealtimeSessionState = RealtimeSessionState.INITIALIZING
    ws: Optional[WebSocketClientProtocol] = None
    started_at: float = field(default_factory=time.time)
    turn_count: int = 0
    last_child_transcript: str = ""

    # Audio state tracking (for echo prevention)
    # CRITICAL: Start True because tutor speaks first - blocks audio during init
    is_model_speaking: bool = True
    model_speech_ended_at: float = 0.0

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
            # Connect to Realtime API WebSocket
            url = "wss://api.openai.com/v1/realtime?model=gpt-4o-realtime-preview"
            headers = {
                "Authorization": f"Bearer {self.settings.openai_api_key}",
                "OpenAI-Beta": "realtime=v1",
            }

            # websockets 15.x uses additional_headers parameter
            self.ws = await websockets.connect(url, additional_headers=headers)
            self.state = RealtimeSessionState.CONNECTED
            logger.info(f"REALTIME SESSION {self.session_id}: WebSocket connected")

            # Configure session
            await self._configure_session()

            # Start receiving messages
            self._receive_task = asyncio.create_task(self._receive_loop())

            # Send initial greeting/prompt
            await self._send_initial_prompt()

            self.state = RealtimeSessionState.TUTORING
            return True

        except Exception as e:
            logger.error(f"REALTIME SESSION {self.session_id}: Failed to start: {e}")
            self.state = RealtimeSessionState.ERROR
            return False

    async def _configure_session(self) -> None:
        """Send session configuration to Realtime API."""
        # Use Server VAD (silence-based) for tutoring
        # Semantic VAD waits for "semantically complete" utterances (full sentences),
        # but children making phonetic sounds like "kuh" aren't semantically complete.
        # Server VAD triggers speech_stopped after silence_duration_ms of quiet.
        turn_detection = {
            "type": "server_vad",
            "threshold": 0.5,  # Sensitivity (0.0-1.0, lower = more sensitive)
            "silence_duration_ms": 1200,  # Wait 1.2s of silence before ending turn
            "prefix_padding_ms": 300,  # Include 300ms of audio before speech detected
            "create_response": True,  # Auto-respond when child finishes
            "interrupt_response": True,  # Allow child to interrupt tutor
        }

        config = {
            "type": "session.update",
            "session": {
                "modalities": ["audio", "text"],
                "instructions": self.context.to_system_prompt(),
                "voice": "coral",  # Warm, friendly voice for children
                "input_audio_format": "pcm16",
                "output_audio_format": "pcm16",
                "input_audio_transcription": {
                    "model": "whisper-1"
                },
                "turn_detection": turn_detection,
                "tools": self._get_tools(),
                "tool_choice": "auto",
                "temperature": 0.7,
                "max_response_output_tokens": 1024,  # Audio needs more tokens than text
            }
        }

        logger.info(f"REALTIME {self.session_id}: Using Server VAD (silence_duration={turn_detection['silence_duration_ms']}ms)")
        await self._send(config)

    def _get_tools(self) -> List[Dict[str, Any]]:
        """Define tools available to the Realtime API."""
        return [
            {
                "type": "function",
                "name": "cue_visual_attention",
                "description": "Highlight/pulse the word on screen to draw attention",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "style": {
                            "type": "string",
                            "enum": ["pulse", "highlight"],
                            "description": "Visual style for the cue"
                        }
                    },
                    "required": []
                }
            },
            {
                "type": "function",
                "name": "prompt_phonetic_sound",
                "description": "Focus attention on a specific sound/grapheme in the word",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "grapheme": {
                            "type": "string",
                            "description": "The letters to highlight (e.g., 'ch', 'oa')"
                        },
                        "sound_description": {
                            "type": "string",
                            "description": "Kid-friendly description of the sound"
                        }
                    },
                    "required": ["grapheme"]
                }
            },
            {
                "type": "function",
                "name": "model_blending_assist",
                "description": "Show the word broken into segments for blending",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "segments": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Word segments to blend (e.g., ['c', 'a', 't'])"
                        }
                    },
                    "required": ["segments"]
                }
            },
            {
                "type": "function",
                "name": "supply_word_model",
                "description": "Give the child the word (use only as last resort)",
                "parameters": {
                    "type": "object",
                    "properties": {},
                    "required": []
                }
            },
            {
                "type": "function",
                "name": "end_tutoring_session",
                "description": "End tutoring and advance to next word if successful. IMPORTANT: You MUST call this with success=true when the child reads the word correctly - this is what moves them forward!",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "success": {
                            "type": "boolean",
                            "description": "True if child read the word correctly - this advances to next word"
                        },
                        "reason": {
                            "type": "string",
                            "description": "Reason for ending (e.g., 'word_correct', 'child_skip', 'gave_word')"
                        }
                    },
                    "required": ["success", "reason"]
                }
            }
        ]

    async def _send_initial_prompt(self) -> None:
        """Send initial prompt to start tutoring conversation."""
        # CRITICAL: Clear any audio that accumulated during connection setup
        # Otherwise Semantic VAD will detect it as speech and cancel our response
        await self._send({"type": "input_audio_buffer.clear"})
        logger.info(f"REALTIME {self.session_id}: Cleared input buffer before initial response")

        # Create initial response request - tutor speaks first
        await self._send({
            "type": "response.create",
            "response": {
                "modalities": ["audio", "text"],
            }
        })

    async def send_audio(self, audio_bytes: bytes) -> None:
        """Send audio chunk from child to Realtime API.

        Audio is resampled from 16kHz (client format) to 24kHz (OpenAI format).

        ECHO PREVENTION: Audio is dropped while model is speaking and for 300ms
        after (echo tail) to prevent tutor audio from triggering VAD.
        """
        # DIAGNOSTIC: Log every call to understand audio flow
        logger.info(
            f"REALTIME {self.session_id}: send_audio - "
            f"state={self.state.value}, is_speaking={self.is_model_speaking}, bytes={len(audio_bytes)}"
        )

        if self.state not in (RealtimeSessionState.TUTORING, RealtimeSessionState.AWAITING_RESPONSE):
            logger.info(f"REALTIME {self.session_id}: DROPPED - state={self.state.value}")
            return

        # ECHO PREVENTION: Don't send audio while model is speaking
        if self.is_model_speaking:
            logger.info(f"REALTIME {self.session_id}: DROPPED - model speaking")
            return

        # ECHO TAIL: Don't send audio for 300ms after model stops (catches reverb/echo)
        echo_tail_seconds = 0.3
        time_since_speech_ended = time.time() - self.model_speech_ended_at
        if self.model_speech_ended_at > 0 and time_since_speech_ended < echo_tail_seconds:
            logger.info(f"REALTIME {self.session_id}: DROPPED - echo tail ({time_since_speech_ended:.2f}s)")
            return

        # Resample 16kHz -> 24kHz for OpenAI Realtime API
        audio_24k = resample_16k_to_24k(audio_bytes)
        logger.info(f"REALTIME {self.session_id}: SENT {len(audio_24k)} bytes to OpenAI")

        audio_b64 = base64.b64encode(audio_24k).decode("ascii")
        await self._send({
            "type": "input_audio_buffer.append",
            "audio": audio_b64
        })

    async def _receive_loop(self) -> None:
        """Process incoming messages from Realtime API.

        Uses async iteration for clean message handling.
        Semantic VAD handles turn detection automatically.
        """
        try:
            async for message in self.ws:
                if self.state in (RealtimeSessionState.CLOSING, RealtimeSessionState.CLOSED):
                    break

                event = json.loads(message)
                await self._handle_event(event)

                # Check session timeout
                if time.time() - self.started_at > self.max_duration_seconds:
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

        # =====================================================================
        # EVENT LOGGING - Log all events for debugging
        # =====================================================================
        if event_type.startswith("error"):
            logger.error(f"REALTIME {self.session_id}: ERROR event: {event}")
        elif event_type in ("session.created", "session.updated"):
            logger.info(f"REALTIME {self.session_id}: {event_type} - Session configured")
        elif event_type == "response.created":
            # CRITICAL: Start echo prevention IMMEDIATELY when response starts
            # Otherwise incoming audio can trigger VAD before any audio is generated
            self.is_model_speaking = True
            logger.info(f"REALTIME {self.session_id}: response.created - Model starting response (echo prevention ON)")
        elif event_type == "response.audio.delta":
            # Log audio output at INFO level for debugging (not the full base64 - just size)
            delta = event.get("delta", "")
            logger.info(f"REALTIME {self.session_id}: Audio delta received ({len(delta)} chars)")
        elif event_type == "input_audio_buffer.speech_started":
            logger.info(f"REALTIME {self.session_id}: *** SPEECH DETECTED ***")
        elif event_type == "input_audio_buffer.speech_stopped":
            logger.info(f"REALTIME {self.session_id}: Speech ended")
        elif event_type == "input_audio_buffer.committed":
            logger.info(f"REALTIME {self.session_id}: Audio buffer committed")
        elif event_type == "conversation.item.input_audio_transcription.completed":
            transcript = event.get("transcript", "")
            logger.info(f"REALTIME {self.session_id}: Child said: '{transcript}'")
        elif event_type == "response.output_item.done":
            logger.debug(f"REALTIME {self.session_id}: Output item done")
        elif event_type.startswith("response."):
            logger.debug(f"REALTIME {self.session_id}: {event_type}")
        elif event_type.startswith("conversation."):
            logger.debug(f"REALTIME {self.session_id}: {event_type}")
        else:
            logger.debug(f"REALTIME {self.session_id}: {event_type}")

        # =====================================================================
        # ERROR HANDLING - Handle API errors
        # =====================================================================
        if event_type == "error":
            error_data = event.get("error", {})
            error_type = error_data.get("type", "unknown")
            error_code = error_data.get("code", "unknown")
            error_msg = error_data.get("message", "No message")
            logger.error(
                f"REALTIME {self.session_id}: API Error - "
                f"type={error_type}, code={error_code}, message={error_msg}"
            )
            # End session on critical errors
            if error_type in ("invalid_request_error", "server_error", "rate_limit_error"):
                await self.end(success=False, reason=f"api_error:{error_code}")
            return

        # =====================================================================
        # AUDIO OUTPUT - Forward to client for playback
        # =====================================================================
        if event_type == "response.audio.delta":
            audio_b64 = event.get("delta", "")
            if audio_b64:
                # Track that model is speaking (for echo prevention)
                self.is_model_speaking = True
                if self.on_audio_output:
                    audio_bytes = base64.b64decode(audio_b64)
                    self.on_audio_output(audio_bytes)

        elif event_type == "response.audio.done":
            # Model finished speaking - record timestamp for echo tail window
            self.is_model_speaking = False
            self.model_speech_ended_at = time.time()
            logger.info(f"REALTIME {self.session_id}: Audio output complete - echo tail window started")
            # Notify frontend that tutor is done speaking (so it can resume sending audio)
            if self.on_audio_done:
                self.on_audio_done()

        # =====================================================================
        # RESPONSE CANCELLATION - VAD interrupted the response
        # =====================================================================
        elif event_type == "response.cancelled":
            reason = event.get("reason", "unknown")
            logger.warning(f"REALTIME {self.session_id}: Response CANCELLED - reason: {reason}")
            self.is_model_speaking = False
            self.model_speech_ended_at = time.time()  # Start echo tail

        # =====================================================================
        # TRANSCRIPTION - Child's speech transcribed
        # =====================================================================
        elif event_type == "conversation.item.input_audio_transcription.completed":
            transcript = event.get("transcript", "")
            self.last_child_transcript = transcript
            self.turn_count += 1

            if self.on_transcript:
                self.on_transcript(transcript, True)

            # Check if child said the word correctly
            if self._check_word_correct(transcript):
                logger.info(f"REALTIME {self.session_id}: Word correct! Ending session.")
                await self.end(success=True, reason="word_correct")

            # Check for skip commands
            elif self._check_skip_command(transcript):
                logger.info(f"REALTIME {self.session_id}: Skip command detected. Ending session.")
                await self.end(success=False, reason="child_skip")

            # Check max turns
            elif self.turn_count >= self.max_turns:
                logger.info(f"REALTIME {self.session_id}: Max turns ({self.max_turns}) reached.")
                await self.end(success=False, reason="max_turns")

        # =====================================================================
        # FUNCTION CALLS - Tool use from the model
        # =====================================================================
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

        # =====================================================================
        # RESPONSE DONE - Model finished speaking
        # =====================================================================
        elif event_type == "response.done":
            # Get response details for debugging
            response_obj = event.get("response", {})
            status = response_obj.get("status", "unknown")
            output = response_obj.get("output", [])
            status_details = response_obj.get("status_details", {})

            logger.info(
                f"REALTIME {self.session_id}: Response done - "
                f"status={status}, outputs={len(output)}, details={status_details}"
            )

            # RECOVERY: If first response was cancelled (tutor never spoke), retry
            if status == "cancelled" and self.turn_count == 0:
                logger.warning(
                    f"REALTIME {self.session_id}: First response cancelled, retrying..."
                )
                # Clear any stale audio in buffer
                await self._send({"type": "input_audio_buffer.clear"})
                # Request new response
                await self._send({
                    "type": "response.create",
                    "response": {"modalities": ["audio", "text"]}
                })
                # Keep blocking audio during retry
                self.is_model_speaking = True
                return  # Don't change state, wait for next response

            # Reset speaking flag but DON'T restart echo tail here
            # response.audio.done already set model_speech_ended_at when audio finished
            # Resetting it here would restart the 300ms echo tail and drop child audio
            self.is_model_speaking = False

            # Model finished speaking, Server VAD will auto-trigger response when child speaks
            self.state = RealtimeSessionState.AWAITING_RESPONSE

    async def _handle_tool_call(self, name: str, args: Dict[str, Any], call_id: str) -> None:
        """Handle tool call from Realtime API."""
        logger.info(f"REALTIME SESSION {self.session_id}: Tool call {name}({args})")

        # Special handling for end_tutoring_session
        if name == "end_tutoring_session":
            success = args.get("success", False)
            reason = args.get("reason", "tutor_decision")
            await self.end(success=success, reason=reason)
            return

        # Forward tool call to main WebSocket for frontend
        if self.on_tool_call:
            # Add word context to args
            args["word"] = self.context.word
            self.on_tool_call(name, args)

        # Send function result back (required to complete the tool call)
        # NOTE: We do NOT call response.create() here - let VAD detect child speech
        # and auto-trigger the next response. Calling response.create() would make
        # the tutor keep talking without waiting for the child.
        await self._send({
            "type": "conversation.item.create",
            "item": {
                "type": "function_call_output",
                "call_id": call_id,
                "output": json.dumps({"status": "displayed_to_child"})
            }
        })

    def _check_word_correct(self, transcript: str) -> bool:
        """Check if child said the target word correctly."""
        from difflib import SequenceMatcher

        transcript_clean = "".join(c for c in transcript.lower() if c.isalnum())
        target_clean = "".join(c for c in self.context.word.lower() if c.isalnum())

        if not transcript_clean or not target_clean:
            return False

        # Check for exact match or high similarity
        if transcript_clean == target_clean:
            return True

        # Fuzzy match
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

        # Notify callback
        if self.on_session_end:
            self.on_session_end(success, reason)

        # Close WebSocket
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
        if self.ws:
            try:
                await self.ws.send(json.dumps(data))
            except Exception as e:
                logger.error(f"REALTIME SESSION {self.session_id}: Send error: {e}")


class RealtimeTutoringManager:
    """Manages Realtime tutoring sessions for a reading session."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.active_session: Optional[RealtimeTutoringSession] = None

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
        on_audio_output: Callable[[bytes], None],
        on_audio_done: Callable[[], None],
        on_transcript: Callable[[str, bool], None],
        on_tool_call: Callable[[str, Dict[str, Any]], None],
        on_session_end: Callable[[bool, str], None],
    ) -> bool:
        """Start a new Realtime tutoring session."""
        # End any existing session
        if self.active_session:
            await self.active_session.end(success=False, reason="new_session")

        session_id = f"rt_{uuid.uuid4().hex[:8]}"
        self.active_session = RealtimeTutoringSession(
            session_id=session_id,
            context=context,
            settings=self.settings,
            on_audio_output=on_audio_output,
            on_audio_done=on_audio_done,
            on_transcript=on_transcript,
            on_tool_call=on_tool_call,
            on_session_end=on_session_end,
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
        """Interrupt the session because ASR detected the child said the word correctly.

        This is called when the ASR model detects a correct word during realtime mode,
        allowing for faster response than waiting for the Realtime API's transcription.
        """
        if self.active_session:
            logger.info(f"REALTIME: ASR-triggered interrupt for correct word")
            await self.active_session.end(success=True, reason="asr_detected_correct")
            self.active_session = None


__all__ = [
    "RealtimeTutoringSession",
    "RealtimeTutoringManager",
    "TutoringContext",
    "RealtimeSessionState",
]
