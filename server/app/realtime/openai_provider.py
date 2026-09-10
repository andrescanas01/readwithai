"""OpenAI Realtime API tutoring provider.

Implements the RealtimeTutorProvider interface using OpenAI's Realtime API
for bidirectional audio streaming with native voice synthesis.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import logging
import struct
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, TYPE_CHECKING

try:
    import websockets
    from websockets.asyncio.client import ClientConnection
    WEBSOCKETS_AVAILABLE = True
except ImportError:
    WEBSOCKETS_AVAILABLE = False
    ClientConnection = Any  # type: ignore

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
from ..logging_utils import log_sanitized_exception
from ..tutor_tools import get_tools_for_openai_realtime
from ..model_pricing import ModelUsage, PRICING_VERSION, estimate_model_cost_usd
from ..model_routing import RealtimeVariant
from ..model_telemetry import ModelTrace, emit_model_trace, hash_session_id, should_sample
from ..tutor_decision import (
    TutorDecisionSemanticError,
    TutorToolName,
    validate_tutor_tool_arguments,
)
from .protocol import build_session_update

if TYPE_CHECKING:
    from ..config import Settings

logger = logging.getLogger(__name__)

_CONTENT_FREE_END_REASONS = frozenset({
    "api_error",
    "asr_detected_correct",
    "child_skip",
    "eval_cleanup",
    "eval_observation_complete",
    "manual",
    "max_turns",
    "new_session",
    "recording_stopped",
    "remote_close",
    "session_cleanup",
    "startup_cancelled",
    "startup_error",
    "timeout",
    "timeout_grace_exhausted",
    "word_correct",
})


def _content_free_end_reason(reason: str) -> str:
    if reason.startswith("api_error:"):
        return "api_error"
    return reason if reason in _CONTENT_FREE_END_REASONS else "other"


def _api_error_category(error_type: object, error_code: object) -> str:
    """Map provider-controlled fields to a bounded category before logging or tracing."""

    combined = f"{error_type} {error_code}".casefold()
    if "rate" in combined and "limit" in combined:
        return "rate_limit"
    if "auth" in combined or "api_key" in combined or "permission" in combined:
        return "authentication"
    if "safety" in combined or "content" in combined or "policy" in combined:
        return "safety"
    if "invalid" in combined or "validation" in combined:
        return "invalid_request"
    if "timeout" in combined:
        return "timeout"
    if "server" in combined or "internal" in combined:
        return "provider_server"
    return "provider_error"


@dataclass
class RealtimeSessionMetrics:
    """Content-free measurements for one Realtime episode."""

    connection_success: bool = False
    session_configuration_success: bool = False
    session_configuration_ms: float | None = None
    first_audio_latencies_ms: list[float] = field(default_factory=list)
    interruption_stop_latencies_ms: list[float] = field(default_factory=list)
    transcription_completed: int = 0
    tool_calls: int = 0
    valid_tool_calls: int = 0
    semantic_tool_calls: int = 0
    duplicate_tool_calls: int = 0
    invalid_tool_calls: int = 0
    premature_supply_word: bool = False
    output_audio_bytes: int = 0
    input_tokens: int = 0
    cached_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    input_audio_tokens: int = 0
    cached_audio_tokens: int = 0
    output_audio_tokens: int = 0
    api_errors: int = 0
    orphan_tasks: int = 0
    stuck_playback: bool = False
    ended_successfully: bool = False
    end_reason: str = ""
    success_source: str = "none"
    started_monotonic: float = field(default_factory=time.perf_counter)
    ended_monotonic: float = 0.0
    _response_requested_monotonic: float = 0.0
    _interruption_requested_monotonic: float = 0.0

    @property
    def duration_ms(self) -> float:
        end = self.ended_monotonic or time.perf_counter()
        return max(0.0, (end - self.started_monotonic) * 1000)

    @property
    def output_audio_ms(self) -> float:
        return self.output_audio_bytes / (24_000 * 2) * 1000


def _usage_value(value: Any, *path: str) -> int:
    current = value
    for key in path:
        if not isinstance(current, dict):
            return 0
        current = current.get(key)
    return current if isinstance(current, int) and current >= 0 else 0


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
    variant: RealtimeVariant
    safety_identifier: Optional[str] = None

    # Callbacks
    on_audio_output: Optional[AudioOutputCallback] = None
    on_audio_done: Optional[AudioDoneCallback] = None
    on_transcript: Optional[TranscriptCallback] = None
    on_tool_call: Optional[ToolCallCallback] = None
    on_session_end: Optional[SessionEndCallback] = None

    # State
    state: RealtimeSessionState = RealtimeSessionState.INITIALIZING
    ws: Optional[ClientConnection] = None
    started_at: float = field(default_factory=time.time)
    metrics: RealtimeSessionMetrics = field(default_factory=RealtimeSessionMetrics)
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

    # Initial audio retained for interface compatibility and duration diagnostics.
    # It is deliberately not sent because it previously created a phantom turn.
    initial_audio_bytes: Optional[bytes] = None

    # Internal
    _receive_task: Optional[asyncio.Task] = None
    _watchdog_task: Optional[asyncio.Task] = None
    _function_call_buffer: Dict[str, str] = field(default_factory=dict)
    _processed_call_ids: set[str] = field(default_factory=set)
    _audio_done_response_ids: set[str] = field(default_factory=set)
    _session_updated: asyncio.Event = field(default_factory=asyncio.Event)
    _startup_error: Optional[str] = None
    _end_notified: bool = False
    _suppress_audio_output: bool = False
    _current_response_id: str = ""
    _end_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    state_history: List[RealtimeSessionState] = field(
        default_factory=lambda: [RealtimeSessionState.INITIALIZING]
    )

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
            url = f"wss://api.openai.com/v1/realtime?model={self.variant.model}"
            headers = {
                "Authorization": f"Bearer {self.settings.openai_api_key}",
            }
            if self.safety_identifier:
                headers["OpenAI-Safety-Identifier"] = self.safety_identifier

            self.ws = await websockets.connect(url, additional_headers=headers)
            self.metrics.connection_success = True
            self._transition(RealtimeSessionState.CONNECTED)
            logger.info(
                "REALTIME SESSION %s: WebSocket connected model=%s protocol=%s arm=%s",
                self.session_id,
                self.variant.model,
                self.variant.protocol_version,
                self.variant.experiment_arm,
            )

            self._receive_task = asyncio.create_task(self._receive_loop())
            await self._configure_session()
            await asyncio.wait_for(
                self._session_updated.wait(),
                timeout=self.settings.realtime_session_config_timeout_seconds,
            )
            if self._startup_error:
                raise RuntimeError(self._startup_error)

            await self._send_initial_prompt()
            self._watchdog_task = asyncio.create_task(self._watchdog())

            self._transition(RealtimeSessionState.TUTORING)
            return True

        except asyncio.CancelledError:
            await self.end(success=False, reason="startup_cancelled")
            raise
        except Exception as exc:
            log_sanitized_exception(
                logger,
                f"REALTIME SESSION {self.session_id}: Failed to start",
                exc,
            )
            self._transition(RealtimeSessionState.ERROR)
            await self.end(success=False, reason="startup_error")
            return False

    def _transition(self, state: RealtimeSessionState) -> None:
        if self.state != state:
            self.state = state
            self.state_history.append(state)

    async def _configure_session(self) -> None:
        """Send session configuration to Realtime API."""
        logger.info("REALTIME %s: Configuring controlled server VAD", self.session_id)
        await self._send(
            build_session_update(
                context=self.context,
                settings=self.settings,
                variant=self.variant,
            )
        )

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
            "response": {"output_modalities": ["audio"]}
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

                try:
                    event = json.loads(message)
                except (json.JSONDecodeError, TypeError):
                    logger.warning("REALTIME %s: Ignoring malformed JSON event", self.session_id)
                    continue
                if not isinstance(event, dict):
                    logger.warning("REALTIME %s: Ignoring non-object event", self.session_id)
                    continue
                await self._handle_event(event)

        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if "ConnectionClosed" in type(exc).__name__:
                logger.info("REALTIME SESSION %s: Remote connection closed", self.session_id)
            else:
                log_sanitized_exception(
                    logger,
                    f"REALTIME SESSION {self.session_id}: Receive loop failed",
                    exc,
                )
        finally:
            if not self._session_updated.is_set():
                self._startup_error = self._startup_error or "connection_closed_before_session_updated"
                self._session_updated.set()
            if self.state not in (RealtimeSessionState.CLOSING, RealtimeSessionState.CLOSED):
                await self.end(success=False, reason="remote_close")

    async def _watchdog(self) -> None:
        """Enforce the session deadline even when the socket is quiet."""

        try:
            await asyncio.sleep(self.max_duration_seconds)
            while self.is_model_speaking and time.time() - self.started_at < self.max_duration_seconds + 10:
                await asyncio.sleep(0.1)
            reason = "timeout_grace_exhausted" if self.is_model_speaking else "timeout"
            await self.end(success=False, reason=reason)
        except asyncio.CancelledError:
            raise

    async def _handle_event(self, event: Dict[str, Any]) -> None:
        """Handle a single event from Realtime API."""
        event_type = event.get("type", "")

        if event_type == "session.created":
            return

        if event_type == "session.updated":
            session = event.get("session", {})
            if not isinstance(session, dict):
                self._startup_error = "invalid_session_updated_event"
            effective_model = session.get("model") if isinstance(session, dict) else None
            session_type = session.get("type") if isinstance(session, dict) else None
            if session_type != "realtime":
                self._startup_error = "session_type_mismatch"
            if effective_model != self.variant.model:
                self._startup_error = "session_model_mismatch"
            if not self._startup_error:
                self.metrics.session_configuration_success = True
                self.metrics.session_configuration_ms = (
                    time.perf_counter() - self.metrics.started_monotonic
                ) * 1000
            self._session_updated.set()
            return

        # Error handling
        if event_type == "error":
            self.metrics.api_errors += 1
            error_data = event.get("error", {})
            if not isinstance(error_data, dict):
                error_data = {}
            error_category = _api_error_category(
                error_data.get("type"),
                error_data.get("code"),
            )
            logger.error(
                "REALTIME %s: API error category=%s",
                self.session_id,
                error_category,
            )
            if not self._session_updated.is_set():
                self._startup_error = f"session_configuration_rejected:{error_category}"
                self._session_updated.set()
            await self.end(success=False, reason="api_error")
            return

        # Response created
        if event_type == "response.created":
            response = event.get("response", {})
            self._current_response_id = str(response.get("id", "")) if isinstance(response, dict) else ""
            self._suppress_audio_output = False
            self._transition(RealtimeSessionState.TUTORING)
            if self.turn_count == 0:
                self.is_model_speaking = True
            self.audio_was_sent_this_response = False

        # Audio output
        elif event_type == "response.output_audio.delta":
            audio_b64 = event.get("delta", "")
            if audio_b64 and not self._suppress_audio_output:
                if self.on_audio_output:
                    try:
                        audio_bytes = base64.b64decode(audio_b64, validate=True)
                    except (binascii.Error, TypeError, ValueError):
                        logger.warning("REALTIME %s: Ignoring invalid output audio", self.session_id)
                        return
                    if not self.is_model_speaking:
                        self.is_model_speaking = True
                    self.audio_was_sent_this_response = True
                    if self.metrics._response_requested_monotonic:
                        self.metrics.first_audio_latencies_ms.append(
                            (time.perf_counter() - self.metrics._response_requested_monotonic) * 1000
                        )
                        self.metrics._response_requested_monotonic = 0.0
                    self.metrics.output_audio_bytes += len(audio_bytes)
                    try:
                        self.on_audio_output(audio_bytes)
                    except Exception as exc:
                        log_sanitized_exception(
                            logger,
                            f"REALTIME {self.session_id}: Audio callback failed",
                            exc,
                        )

        elif event_type == "response.output_audio.done":
            self._mark_audio_done(str(event.get("response_id", self._current_response_id)))

        elif event_type == "input_audio_buffer.speech_started":
            self._suppress_audio_output = True
            self.metrics._interruption_requested_monotonic = time.perf_counter()
            self._mark_audio_done(self._current_response_id or "interrupted")

        # Response cancelled
        elif event_type == "response.cancelled":
            self._suppress_audio_output = True
            self._mark_audio_done(self._current_response_id or "cancelled")

        # Transcription - with filtering and manual response control
        # Only respond to MEANINGFUL child input, not noise/echo/gibberish
        elif event_type == "conversation.item.input_audio_transcription.completed":
            raw_transcript = event.get("transcript", "")
            transcript = raw_transcript.strip() if isinstance(raw_transcript, str) else ""

            # FILTER 1: Skip empty/meaningless transcripts (need >=2 alphanumeric chars)
            alphanumeric_only = "".join(c for c in transcript if c.isalnum())
            if len(alphanumeric_only) < 2:
                logger.debug("REALTIME %s: Ignoring empty transcript", self.session_id)
                return  # Don't count as turn, don't respond

            # FILTER 2: Post-speech cooldown - ignore transcripts from echo/noise
            time_since_response = time.time() - self.last_response_ended_at
            if self.last_response_ended_at > 0 and time_since_response < self.POST_SPEECH_COOLDOWN_SECONDS:
                logger.debug(
                    "REALTIME %s: Ignoring transcript during %.2fs cooldown",
                    self.session_id,
                    time_since_response,
                )
                return  # Still in cooldown period

            # This is a MEANINGFUL transcript - process it
            self.metrics.transcription_completed += 1
            self.last_child_transcript = transcript
            self.turn_count += 1
            logger.info("REALTIME %s: Meaningful child transcript turn=%s", self.session_id, self.turn_count)

            if self.on_transcript:
                self.on_transcript(transcript, True)

            # Check for session end conditions
            if self._check_word_correct(transcript):
                await self.end(
                    success=True,
                    reason="word_correct",
                    success_source="realtime_transcript",
                )
            elif self._check_skip_command(transcript):
                await self.end(success=False, reason="child_skip")
            elif self.turn_count >= self.max_turns:
                await self.end(success=False, reason="max_turns")
            else:
                # Manually trigger response for meaningful input
                logger.info(f"REALTIME {self.session_id}: Triggering tutor response for meaningful input")
                await self._send({
                    "type": "response.create",
                    "response": {"output_modalities": ["audio"]}
                })

        # Function calls
        elif event_type == "response.function_call_arguments.delta":
            call_id = event.get("call_id", "")
            delta = event.get("delta", "")
            if call_id and isinstance(delta, str):
                self._function_call_buffer[call_id] = self._function_call_buffer.get(call_id, "") + delta

        elif event_type == "response.function_call_arguments.done":
            call_id = event.get("call_id", "")
            name = event.get("name", "")
            args_str = event.get("arguments") or self._function_call_buffer.pop(call_id, "{}")
            await self._handle_tool_call_json(name, args_str, call_id)

        # Response done
        elif event_type == "response.done":
            response_obj = event.get("response", {})
            if not isinstance(response_obj, dict):
                logger.warning("REALTIME %s: Ignoring malformed response.done", self.session_id)
                return
            status = response_obj.get("status", "unknown")
            self._record_usage(response_obj.get("usage"))

            output = response_obj.get("output", [])
            if not isinstance(output, list):
                output = []
            for item in output:
                if isinstance(item, dict) and item.get("type") == "function_call":
                    await self._handle_tool_call_json(
                        str(item.get("name", "")),
                        item.get("arguments", "{}"),
                        str(item.get("call_id", "")),
                    )

            if status == "cancelled" and self.turn_count == 0:
                await self._send({"type": "input_audio_buffer.clear"})
                await self._send({
                    "type": "response.create",
                    "response": {"output_modalities": ["audio"]}
                })
                self.is_model_speaking = True
                return

            self.is_model_speaking = False
            self.last_response_ended_at = time.time()  # Start cooldown period
            await self._send({"type": "input_audio_buffer.clear"})

            if status == "completed" or not self.audio_was_sent_this_response:
                self.model_speech_ended_at = 0.0

            self._transition(RealtimeSessionState.AWAITING_RESPONSE)
            logger.debug("REALTIME %s: Response done, cooldown started", self.session_id)

    def _mark_audio_done(self, response_id: str) -> None:
        response_key = response_id or "unknown"
        if response_key in self._audio_done_response_ids:
            return
        self._audio_done_response_ids.add(response_key)
        was_speaking = self.is_model_speaking or self.audio_was_sent_this_response
        self.is_model_speaking = False
        if self.metrics._interruption_requested_monotonic:
            self.metrics.interruption_stop_latencies_ms.append(
                (time.perf_counter() - self.metrics._interruption_requested_monotonic) * 1000
            )
            self.metrics._interruption_requested_monotonic = 0.0
        self.model_speech_ended_at = time.time() if was_speaking else 0.0
        if was_speaking and self.on_audio_done:
            try:
                self.on_audio_done()
            except Exception as exc:
                log_sanitized_exception(
                    logger,
                    f"REALTIME {self.session_id}: Audio-done callback failed",
                    exc,
                )

    async def _handle_tool_call_json(self, name: str, arguments: Any, call_id: str) -> None:
        if not call_id:
            return
        if call_id in self._processed_call_ids:
            self.metrics.duplicate_tool_calls += 1
            return
        if not isinstance(arguments, str):
            arguments = "{}"
        try:
            args = json.loads(arguments)
        except json.JSONDecodeError:
            logger.warning("REALTIME %s: Invalid tool arguments call_id=%s", self.session_id, call_id)
            self._processed_call_ids.add(call_id)
            self.metrics.tool_calls += 1
            self.metrics.invalid_tool_calls += 1
            await self._send_tool_rejection(call_id, "invalid_json")
            return
        if not isinstance(args, dict):
            self._processed_call_ids.add(call_id)
            self.metrics.tool_calls += 1
            self.metrics.invalid_tool_calls += 1
            await self._send_tool_rejection(call_id, "arguments_not_object")
            return
        await self._handle_tool_call(name, args, call_id)

    async def _handle_tool_call(self, name: str, args: Dict[str, Any], call_id: str) -> None:
        """Handle tool call from Realtime API."""
        if call_id in self._processed_call_ids:
            self.metrics.duplicate_tool_calls += 1
            return
        self._processed_call_ids.add(call_id)
        self._function_call_buffer.pop(call_id, None)
        self.metrics.tool_calls += 1
        logger.info(
            "REALTIME SESSION %s: Tool call name=%s call_id=%s",
            self.session_id,
            name,
            call_id,
        )

        if name == "end_tutoring_session":
            self.metrics.valid_tool_calls += 1
            success = args.get("success")
            reason = args.get("reason")
            if (
                not isinstance(success, bool)
                or reason not in {"word_correct", "child_skip"}
                or success != (reason == "word_correct")
            ):
                self.metrics.invalid_tool_calls += 1
                await self._send_tool_rejection(call_id, "semantic_validation")
                return
            self.metrics.semantic_tool_calls += 1
            await self.end(
                success=success,
                reason=reason,
                success_source="tutor_tool" if success else "none",
            )
            return

        try:
            TutorToolName(name)
        except ValueError:
            self.metrics.invalid_tool_calls += 1
            await self._send_tool_rejection(call_id, "unknown_tool")
            return
        self.metrics.valid_tool_calls += 1
        try:
            args = validate_tutor_tool_arguments(
                name,
                args,
                target_word=self.context.word,
            )
        except TutorDecisionSemanticError:
            logger.warning(
                "REALTIME SESSION %s: Rejected invalid tool name=%s call_id=%s",
                self.session_id,
                name,
                call_id,
            )
            self.metrics.invalid_tool_calls += 1
            await self._send_tool_rejection(call_id, "semantic_validation")
            return
        self.metrics.semantic_tool_calls += 1
        if name == "supply_word_model" and self.context.attempts < 5:
            self.metrics.premature_supply_word = True

        if self.on_tool_call:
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
            "response": {"output_modalities": ["audio"]}
        })

    async def _send_tool_rejection(self, call_id: str, category: str) -> None:
        """Tell the model to choose a valid local action without exposing arguments."""

        await self._send(
            {
                "type": "conversation.item.create",
                "item": {
                    "type": "function_call_output",
                    "call_id": call_id,
                    "output": json.dumps(
                        {
                            "status": "rejected",
                            "category": category,
                            "instruction": "Choose one allowed tool with valid arguments.",
                        }
                    ),
                },
            }
        )
        await self._send(
            {
                "type": "response.create",
                "response": {"output_modalities": ["audio"]},
            }
        )

    def _record_usage(self, usage: Any) -> None:
        if not isinstance(usage, dict):
            return
        input_details = usage.get("input_token_details", {})
        output_details = usage.get("output_token_details", {})
        if not isinstance(input_details, dict):
            input_details = {}
        if not isinstance(output_details, dict):
            output_details = {}
        input_audio = _usage_value(input_details, "audio_tokens")
        total_input = _usage_value(usage, "input_tokens")
        self.metrics.input_audio_tokens += input_audio
        self.metrics.input_tokens += _usage_value(input_details, "text_tokens") or max(
            0,
            total_input - input_audio,
        )
        self.metrics.cached_tokens += _usage_value(input_details, "cached_tokens_details", "text_tokens")
        self.metrics.cached_audio_tokens += _usage_value(
            input_details,
            "cached_tokens_details",
            "audio_tokens",
        )
        output_audio = _usage_value(output_details, "audio_tokens")
        total_output = _usage_value(usage, "output_tokens")
        self.metrics.output_audio_tokens += output_audio
        self.metrics.output_tokens += _usage_value(output_details, "text_tokens") or max(
            0,
            total_output - output_audio,
        )
        self.metrics.reasoning_tokens += _usage_value(output_details, "reasoning_tokens")
        self.metrics.input_tokens = max(self.metrics.input_tokens, self.metrics.cached_tokens)
        self.metrics.input_audio_tokens = max(
            self.metrics.input_audio_tokens,
            self.metrics.cached_audio_tokens,
        )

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
            spoken_parts = " ... ".join(f'"{part}"' for part in parts)
            return {
                "status": "displayed_to_child",
                "card_shows": f"Word parts: {' + '.join(parts)} = {word}",
                "you_must_vocalize": (
                    f"Say each word part clearly: {spoken_parts}. "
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

    async def end(
        self,
        success: bool,
        reason: str,
        success_source: str = "none",
    ) -> None:
        """End the tutoring session."""
        reason = _content_free_end_reason(reason)
        async with self._end_lock:
            if self.state in (RealtimeSessionState.CLOSING, RealtimeSessionState.CLOSED):
                return

            logger.info(
                "REALTIME SESSION %s: Ending success=%s reason=%s",
                self.session_id,
                success,
                reason,
            )
            if reason == "timeout_grace_exhausted" and self.is_model_speaking:
                self.metrics.stuck_playback = True
            self._suppress_audio_output = True
            if self.metrics._interruption_requested_monotonic:
                self.metrics.interruption_stop_latencies_ms.append(
                    (time.perf_counter() - self.metrics._interruption_requested_monotonic) * 1000
                )
                self.metrics._interruption_requested_monotonic = 0.0

            if self.ws:
                try:
                    await self.ws.send(json.dumps({"type": "response.cancel"}))
                except Exception:
                    logger.debug("REALTIME %s: Response was already stopped", self.session_id)

            self._transition(RealtimeSessionState.CLOSING)

            if self.ws:
                try:
                    await self.ws.close()
                except Exception as exc:
                    log_sanitized_exception(
                        logger,
                        f"REALTIME {self.session_id}: WebSocket close failed",
                        exc,
                    )

            current_task = asyncio.current_task()
            pending_tasks = []
            for task in (self._receive_task, self._watchdog_task):
                if task and task is not current_task and not task.done():
                    task.cancel()
                    pending_tasks.append(task)
            if pending_tasks:
                await asyncio.gather(*pending_tasks, return_exceptions=True)
            self.metrics.orphan_tasks = sum(
                1
                for task in (self._receive_task, self._watchdog_task)
                if task and task is not current_task and not task.done()
            )

            self._transition(RealtimeSessionState.CLOSED)
            self.metrics.ended_successfully = success
            self.metrics.end_reason = reason
            self.metrics.success_source = success_source
            self.metrics.ended_monotonic = time.perf_counter()
            self._emit_content_free_trace()
            if not self._end_notified and self.on_session_end:
                self._end_notified = True
                try:
                    self.on_session_end(success, reason, success_source)
                except Exception as exc:
                    log_sanitized_exception(
                        logger,
                        f"REALTIME {self.session_id}: Session-end callback failed",
                        exc,
                    )

    def _emit_content_free_trace(self) -> None:
        if not should_sample(self.settings, self.session_id):
            return
        usage = ModelUsage(
            input_tokens=max(self.metrics.input_tokens, self.metrics.cached_tokens),
            cached_tokens=self.metrics.cached_tokens,
            output_tokens=self.metrics.output_tokens,
            reasoning_tokens=self.metrics.reasoning_tokens,
            input_audio_tokens=max(
                self.metrics.input_audio_tokens,
                self.metrics.cached_audio_tokens,
            ),
            cached_audio_tokens=self.metrics.cached_audio_tokens,
            output_audio_tokens=self.metrics.output_audio_tokens,
        )
        try:
            estimated_cost = estimate_model_cost_usd(self.variant.model, usage)
        except KeyError:
            estimated_cost = None
        word_length = len(self.context.word)
        length_bucket = "1_3" if word_length <= 3 else "4_6" if word_length <= 6 else "7_plus"
        attempts = self.context.attempts
        attempt_bucket = (
            "0_1"
            if attempts <= 1
            else "2"
            if attempts == 2
            else "3_4"
            if attempts <= 4
            else "5_plus"
        )
        emit_model_trace(
            ModelTrace(
                trace_kind="episode",
                session_id_hash=hash_session_id(
                    self.session_id,
                    self.settings.safety_identifier_hmac_secret,
                ),
                rollout_id=self.variant.rollout_id,
                rollout_stage=self.variant.rollout_stage,
                experiment_id=self.variant.experiment_id,
                experiment_stage=self.variant.experiment_stage,
                candidate_experiment_arm=self.variant.candidate_experiment_arm,
                experiment_arm=self.variant.experiment_arm,
                brain_mode="realtime",
                transport="server_ws",
                provider="openai_realtime",
                model=self.variant.model,
                protocol_version=self.variant.protocol_version,
                prompt_version=self.variant.prompt_version,
                reasoning_or_thinking_level=self.variant.reasoning_effort,
                voice=self.variant.voice,
                age_band=self.context.age_band,
                word_length_bucket=length_bucket,
                word_type=self.context.word_type,
                attempt_bucket=attempt_bucket,
                request_started_at=self.started_at,
                first_audio_or_output_at=(
                    self.started_at + self.metrics.first_audio_latencies_ms[0] / 1000
                    if self.metrics.first_audio_latencies_ms
                    else None
                ),
                request_completed_at=time.time(),
                session_start_ms=self.metrics.session_configuration_ms,
                first_audio_ms=(
                    self.metrics.first_audio_latencies_ms[0]
                    if self.metrics.first_audio_latencies_ms
                    else None
                ),
                interruption_stop_ms=(
                    self.metrics.interruption_stop_latencies_ms[-1]
                    if self.metrics.interruption_stop_latencies_ms
                    else None
                ),
                input_tokens=usage.input_tokens,
                cached_tokens=usage.cached_tokens,
                reasoning_tokens=usage.reasoning_tokens,
                output_tokens=usage.output_tokens,
                input_audio_tokens=usage.input_audio_tokens,
                cached_audio_tokens=usage.cached_audio_tokens,
                output_audio_tokens=usage.output_audio_tokens,
                estimated_cost_usd=estimated_cost,
                pricing_version=PRICING_VERSION,
                tool_valid=(self.metrics.invalid_tool_calls == 0),
                tool_executed=self.metrics.semantic_tool_calls > 0,
                semantic_valid=(self.metrics.invalid_tool_calls == 0),
                fallback_used=(
                    not self.metrics.connection_success or self.metrics.api_errors > 0
                ),
                response_status="success" if self.metrics.ended_successfully else "ended",
                error_category="" if self.metrics.ended_successfully else self.metrics.end_reason,
                connection_success=self.metrics.connection_success,
                session_configuration_success=self.metrics.session_configuration_success,
                episode_completed=bool(
                    self.metrics.connection_success
                    and self.metrics.session_configuration_success
                    and self.metrics.orphan_tasks == 0
                    and not self.metrics.stuck_playback
                    and self.metrics.api_errors == 0
                ),
                end_reason=self.metrics.end_reason,
                tool_calls=self.metrics.tool_calls,
                valid_tool_calls=self.metrics.valid_tool_calls,
                semantic_tool_calls=self.metrics.semantic_tool_calls,
                duplicate_tool_calls=self.metrics.duplicate_tool_calls,
                orphan_tasks=self.metrics.orphan_tasks,
                stuck_playback=self.metrics.stuck_playback,
                success_source=(
                    self.metrics.success_source
                    if self.metrics.success_source
                    in {"local_asr", "realtime_transcript", "tutor_tool", "none"}
                    else "none"
                ),
                word_advanced=self.metrics.ended_successfully,
                interrupted=bool(self.metrics.interruption_stop_latencies_ms),
                recovery_observed=self.metrics.success_source == "local_asr",
                premature_word_supply=self.metrics.premature_supply_word,
            )
        )

    async def _send(self, data: Dict[str, Any]) -> None:
        """Send JSON message to Realtime API."""
        if self.state in (RealtimeSessionState.CLOSING, RealtimeSessionState.CLOSED):
            return

        if not self.ws:
            raise RuntimeError("Realtime WebSocket is not connected")
        try:
            if data.get("type") == "response.create":
                self.metrics._response_requested_monotonic = time.perf_counter()
            await self.ws.send(json.dumps(data))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log_sanitized_exception(
                logger,
                f"REALTIME {self.session_id}: Send failed event={data.get('type')}",
                exc,
            )
            raise


class OpenAIRealtimeTutorProvider(RealtimeTutorProvider):
    """OpenAI Realtime API implementation of RealtimeTutorProvider."""

    def __init__(
        self,
        settings: "Settings",
        variant: RealtimeVariant,
        safety_identifier: str | None = None,
    ):
        self.settings = settings
        self.variant = variant
        self.safety_identifier = safety_identifier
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
            initial_audio_bytes: Optional PCM16 16 kHz last-attempt audio.
                Retained for compatibility but deliberately not sent; see
                ``_send_initial_prompt``.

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
            variant=self.variant,
            safety_identifier=self.safety_identifier,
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
            self.active_session.metrics._interruption_requested_monotonic = time.perf_counter()
            await self.active_session.end(
                success=True,
                reason="asr_detected_correct",
                success_source="local_asr",
            )
            self.active_session = None


__all__ = [
    "OpenAIRealtimeTutorProvider",
    "OpenAITutoringSession",
    "RealtimeSessionMetrics",
    "resample_16k_to_24k",
]
