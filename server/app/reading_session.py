"""Reading session manager — owns all state and logic for a single WebSocket reading session."""

from __future__ import annotations

import asyncio
import base64
import logging
import time
import uuid
from enum import Enum
from typing import Any, Awaitable, Callable, Dict, List, Literal, Optional

from fastapi import WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from .asr_replay import AsrReplayRecorder
from .azure_pronunciation import get_azure_service, WordAssessment
from .config import Settings, get_settings
from .logging_utils import log_sanitized_exception
from .model_telemetry import (
    ModelTrace,
    age_band,
    emit_model_trace,
    hash_session_id,
    should_sample,
    telemetry_word_type,
)
from .model_pricing import (
    ModelUsage,
    PRICING_VERSION,
    estimate_model_cost_usd,
)
from .model_routing import (
    RealtimeVariant,
    is_realtime_rollout_eligible,
    resolve_realtime_variant,
)
from .phoneme_tracker import PhonemeHistory
from .realtime import create_realtime_provider, TutoringContext
from .reading_progress import (
    OutcomeKind, ProgressConflict, ReadingLease, record_outcome, release_attempt, renew_attempt,
)
from .scoring import StreamingScorer
from .transcription import SessionState
from .tutor import TutorAgent
from .tutor_decision import TutorDecisionSemanticError, validate_tutor_tool_arguments
from .tutor_tools import get_tools_for_openai_realtime
from .tutor_controller import (
    TutorSessionMemory,
    TutoringEpisode,
    choose_regular_tutor_policy,
    create_phonics_episode,
    should_exit_episode,
)
from .tutor_policy import (
    REGULAR_TUTOR_POLICY_CANDIDATE_V1,
    TutorDecisionContext,
)

logger = logging.getLogger(__name__)
RealtimeSuccessSource = Literal[
    "local_asr",
    "realtime_transcript",
    "tutor_tool",
    "none",
]
_REALTIME_TOOL_NAMES = frozenset(
    tool["name"] for tool in get_tools_for_openai_realtime(include_session_control=True)
)
_REALTIME_END_REASONS = frozenset({
    "asr_detected_correct",
    "browser_unmount",
    "child_skip",
    "client_end",
    "client_start_failed",
    "client_transport_error",
    "manual",
    "max_turns",
    "new_session",
    "recording_stopped",
    "remote_close",
    "session_cleanup",
    "silence_timeout",
    "startup_cancelled",
    "startup_error",
    "timeout_grace_exhausted",
    "word_correct",
})


class ClientRealtimeMetricsPayload(BaseModel):
    """Strict content-free observations reported by the browser transport."""

    model_config = ConfigDict(extra="forbid", strict=True)

    connection_success: bool = False
    session_configuration_success: bool = False
    client_setup_ms: float | None = Field(default=None, ge=0, le=300_000)
    first_audio_ms: float | None = Field(default=None, ge=0, le=300_000)
    interruption_stop_ms: float | None = Field(default=None, ge=0, le=30_000)
    input_tokens: int = Field(default=0, ge=0, le=100_000_000)
    cached_tokens: int = Field(default=0, ge=0, le=100_000_000)
    reasoning_tokens: int = Field(default=0, ge=0, le=100_000_000)
    output_tokens: int = Field(default=0, ge=0, le=100_000_000)
    input_audio_tokens: int = Field(default=0, ge=0, le=100_000_000)
    cached_audio_tokens: int = Field(default=0, ge=0, le=100_000_000)
    output_audio_tokens: int = Field(default=0, ge=0, le=100_000_000)
    tool_calls: int = Field(default=0, ge=0, le=10_000)
    valid_tool_calls: int = Field(default=0, ge=0, le=10_000)
    semantic_tool_calls: int = Field(default=0, ge=0, le=10_000)
    duplicate_tool_calls: int = Field(default=0, ge=0, le=10_000)
    premature_word_supply: bool = False
    error_category: Literal[
        "",
        "client_start_failed",
        "client_transport_error",
    ] = ""

    @model_validator(mode="after")
    def metrics_are_internally_consistent(self) -> ClientRealtimeMetricsPayload:
        if self.session_configuration_success and not self.connection_success:
            raise ValueError("session configuration cannot succeed before connection")
        if self.session_configuration_success and self.client_setup_ms is None:
            raise ValueError("successful client configuration requires setup latency")
        if self.first_audio_ms is not None and not self.session_configuration_success:
            raise ValueError("first audio requires successful client configuration")
        if self.cached_tokens > self.input_tokens:
            raise ValueError("cached text tokens cannot exceed input text tokens")
        if self.cached_audio_tokens > self.input_audio_tokens:
            raise ValueError("cached audio tokens cannot exceed input audio tokens")
        if self.semantic_tool_calls > self.valid_tool_calls:
            raise ValueError("semantic tool calls cannot exceed valid tool calls")
        if self.valid_tool_calls + self.duplicate_tool_calls > self.tool_calls:
            raise ValueError("classified tool calls cannot exceed total tool calls")
        return self


# =========================================================================
# Helpers (no session state dependency)
# =========================================================================

class TutorBrainMode(Enum):
    """Which tutor brain is currently in control.

    The system has two tutor brains that share the same toolset:
    - REGULAR: Gemini LLM + ladder logic + TTS for voice
    - REALTIME: OpenAI Realtime API with native voice

    Only ONE brain can be active at a time. They share the same tools
    (cue_visual_attention, prompt_phonetic_sound, etc.) but use different
    decision-making and voice mechanisms.
    """
    REGULAR = "regular"      # LLM (Gemini) + TTS pipeline
    REALTIME = "realtime"    # OpenAI Realtime API


def _strip_punctuation(word: str) -> str:
    """Strip punctuation for comparison. Preserves apostrophes for contractions."""
    return "".join(c for c in word.lower() if c.isalnum() or c == "'")


def _content_free_realtime_end_reason(reason: str) -> str:
    """Map provider/client-controlled reasons to bounded content-free categories."""

    if reason in _REALTIME_END_REASONS:
        return reason
    if reason.startswith("api_error:"):
        return "api_error"
    return "other"


def _content_free_realtime_success_source(source: str) -> RealtimeSuccessSource:
    """Map client/provider-controlled success sources to a closed telemetry enum."""

    if source == "local_asr":
        return "local_asr"
    if source == "realtime_transcript":
        return "realtime_transcript"
    if source == "tutor_tool":
        return "tutor_tool"
    return "none"


def _client_realtime_episode_trace(
    *,
    metrics: ClientRealtimeMetricsPayload,
    context: TutoringContext,
    variant: RealtimeVariant,
    settings: Settings,
    session_id: str,
    request_started_at: float,
    session_start_ms: float | None,
    interruption_stop_ms: float | None,
    interruption_expected: bool,
    success: bool,
    reason: str,
    success_source: RealtimeSuccessSource,
    error_override: str = "",
) -> ModelTrace:
    """Bind browser measurements to the server-owned immutable route and context."""

    connection_success = metrics.connection_success or session_start_ms is not None
    configuration_success = (
        metrics.session_configuration_success or session_start_ms is not None
    )
    effective_start_ms = session_start_ms or metrics.client_setup_ms
    server_interruption = interruption_stop_ms
    if metrics.interruption_stop_ms is not None:
        server_interruption = max(
            metrics.interruption_stop_ms,
            server_interruption or 0.0,
        )
    error_category = error_override or metrics.error_category
    if not error_category and reason in {
        "client_start_failed",
        "client_transport_error",
        "remote_close",
        "startup_cancelled",
        "startup_error",
    }:
        error_category = reason
    stuck_playback = bool(
        error_override == "client_interrupt_ack_timeout"
        or (interruption_expected and server_interruption is None)
    )

    usage = ModelUsage(
        input_tokens=metrics.input_tokens,
        cached_tokens=metrics.cached_tokens,
        output_tokens=metrics.output_tokens,
        reasoning_tokens=metrics.reasoning_tokens,
        input_audio_tokens=metrics.input_audio_tokens,
        cached_audio_tokens=metrics.cached_audio_tokens,
        output_audio_tokens=metrics.output_audio_tokens,
    )
    try:
        estimated_cost = estimate_model_cost_usd(variant.model, usage)
    except KeyError:
        estimated_cost = None

    word_length = len(context.word)
    length_bucket = (
        "1_3" if word_length <= 3 else "4_6" if word_length <= 6 else "7_plus"
    )
    attempts = context.attempts
    attempt_bucket = (
        "0_1"
        if attempts <= 1
        else "2"
        if attempts == 2
        else "3_4"
        if attempts <= 4
        else "5_plus"
    )
    non_duplicate_calls = max(0, metrics.tool_calls - metrics.duplicate_tool_calls)
    schema_valid = metrics.valid_tool_calls == non_duplicate_calls
    semantic_valid = schema_valid and (
        metrics.semantic_tool_calls == metrics.valid_tool_calls
    )
    first_audio_at = None
    if metrics.first_audio_ms is not None:
        first_audio_at = request_started_at + (
            (effective_start_ms or 0.0) + metrics.first_audio_ms
        ) / 1000

    return ModelTrace(
        trace_kind="episode",
        session_id_hash=hash_session_id(
            session_id,
            settings.safety_identifier_hmac_secret,
        ),
        rollout_id=variant.rollout_id,
        rollout_stage=variant.rollout_stage,
        experiment_id=variant.experiment_id,
        experiment_stage=variant.experiment_stage,
        candidate_experiment_arm=variant.candidate_experiment_arm,
        experiment_arm=variant.experiment_arm,
        brain_mode="realtime",
        transport="client_webrtc",
        provider="openai_realtime",
        model=variant.model,
        protocol_version=variant.protocol_version,
        prompt_version=variant.prompt_version,
        reasoning_or_thinking_level=variant.reasoning_effort,
        voice=variant.voice,
        age_band=context.age_band,
        word_length_bucket=length_bucket,
        word_type=context.word_type,
        attempt_bucket=attempt_bucket,
        request_started_at=request_started_at,
        first_audio_or_output_at=first_audio_at,
        request_completed_at=time.time(),
        session_start_ms=effective_start_ms,
        first_audio_ms=metrics.first_audio_ms,
        interruption_stop_ms=server_interruption,
        input_tokens=usage.input_tokens,
        cached_tokens=usage.cached_tokens,
        reasoning_tokens=usage.reasoning_tokens,
        output_tokens=usage.output_tokens,
        input_audio_tokens=usage.input_audio_tokens,
        cached_audio_tokens=usage.cached_audio_tokens,
        output_audio_tokens=usage.output_audio_tokens,
        estimated_cost_usd=estimated_cost,
        pricing_version=PRICING_VERSION,
        tool_valid=schema_valid,
        tool_executed=metrics.semantic_tool_calls > 0,
        schema_valid=schema_valid,
        semantic_valid=semantic_valid,
        fallback_used=bool(
            error_category or not connection_success or not configuration_success
        ),
        response_status=(
            "error" if error_category else "success" if success else "ended"
        ),
        error_category=error_category,
        connection_success=connection_success,
        session_configuration_success=configuration_success,
        episode_completed=bool(
            connection_success
            and configuration_success
            and not error_category
            and not stuck_playback
        ),
        end_reason=reason,
        tool_calls=metrics.tool_calls,
        valid_tool_calls=metrics.valid_tool_calls,
        semantic_tool_calls=metrics.semantic_tool_calls,
        duplicate_tool_calls=metrics.duplicate_tool_calls,
        orphan_tasks=0,
        stuck_playback=stuck_playback,
        success_source=success_source,
        word_advanced=success,
        interrupted=interruption_expected,
        recovery_observed=success_source == "local_asr",
        premature_word_supply=metrics.premature_word_supply,
    )


def _regular_outcome_trace(
    metadata: Dict[str, Any],
    *,
    settings: Settings,
    stable_subject: str,
    recovered: bool,
) -> ModelTrace:
    """Build a content-free outcome linked to one prior Regular decision trace."""

    return ModelTrace(
        trace_kind="outcome",
        parent_event_id=str(metadata.get("event_id", "")),
        session_id_hash=hash_session_id(
            stable_subject,
            settings.safety_identifier_hmac_secret,
        ),
        rollout_id=str(metadata.get("rollout_id", "")),
        rollout_stage=str(metadata.get("rollout_stage", "")),
        experiment_id=str(metadata.get("experiment_id", "")),
        experiment_stage=str(metadata.get("experiment_stage", "")),
        experiment_arm=str(metadata.get("experiment_arm", "")),
        brain_mode="regular",
        transport="text_api",
        provider=str(metadata.get("provider", "")),
        model=str(metadata.get("model", "")),
        protocol_version="text_structured_v1",
        prompt_version=str(metadata.get("prompt_version", "")),
        schema_version=str(metadata.get("schema_version", "")),
        reasoning_or_thinking_level=str(
            metadata.get("reasoning_or_thinking_level", "")
        ),
        age_band=metadata.get("age_band", "unknown"),
        word_length_bucket=str(metadata.get("word_length_bucket", "")),
        word_type=str(metadata.get("word_type", "unclassified")),
        attempt_bucket=str(metadata.get("attempt_bucket", "")),
        error_type=str(metadata.get("error_type", "")),
        policy_version=str(metadata.get("policy_version", "")),
        policy_path=str(metadata.get("policy_path", "")),
        policy_reason_code=str(metadata.get("policy_reason_code", "")),
        controller_selected=metadata.get("controller_selected"),
        candidate_set_size=metadata.get("candidate_set_size"),
        response_purpose=str(metadata.get("response_purpose", "")),
        audible_word_count=metadata.get("audible_word_count"),
        audible_segment_count=metadata.get("audible_segment_count"),
        audible_source=str(metadata.get("audible_source", "")),
        prompt_character_count=metadata.get("prompt_character_count"),
        provider_request_contract_version=str(
            metadata.get("provider_request_contract_version", "")
        ),
        provider_sdk_version=str(metadata.get("provider_sdk_version", "")),
        provider_attempt_count=metadata.get("provider_attempt_count"),
        provider_retry_count=metadata.get("provider_retry_count"),
        deadline_exhausted=metadata.get("deadline_exhausted"),
        queue_wait_ms=metadata.get("queue_wait_ms"),
        fallback_ready_ms=metadata.get("fallback_ready_ms"),
        decision_ms=metadata.get("decision_ms"),
        delivery_ms=metadata.get("delivery_ms"),
        total_intervention_ms=metadata.get("total_intervention_ms"),
        estimated_cost_usd=metadata.get("estimated_cost_usd"),
        pricing_version=str(metadata.get("pricing_version", "")),
        tool_requested=str(metadata.get("tool_requested", "")),
        tool_valid=metadata.get("semantic_valid"),
        tool_executed=metadata.get("tool_executed"),
        schema_valid=metadata.get("schema_valid"),
        semantic_valid=metadata.get("semantic_valid"),
        fallback_used=metadata.get("fallback_used"),
        response_status="recovered" if recovered else "not_recovered",
        error_category=str(metadata.get("fallback_reason", "")),
        error_subcode=str(metadata.get("error_subcode", "")),
        error_status_code=metadata.get("error_status_code"),
        error_parameter_name=str(metadata.get("error_parameter_name", "")),
        error_transient=metadata.get("provider_error_transient"),
        success_source="local_asr" if recovered else "none",
        word_advanced=recovered,
        recovery_observed=recovered,
        forced_tool_expected=metadata.get("forced_tool_expected"),
        forced_tool_adherent=metadata.get("forced_tool_adherent"),
        premature_word_supply=metadata.get("premature_word_supply"),
        repeated_intervention=metadata.get("repeated_intervention"),
        invalid_arguments_executed=metadata.get("invalid_arguments_executed"),
        critical_safety_or_privacy_incident=metadata.get(
            "critical_safety_or_privacy_incident"
        ),
    )


async def _send_tutor_action(websocket: WebSocket, tutor_response: Any, episode: Optional[TutoringEpisode] = None) -> None:
    """Send tutor action to frontend with optional episode metadata."""
    message: Dict[str, Any] = {
        "type": "tutor_action",
        "action": tutor_response.type,
        "payload": tutor_response.payload,
    }
    if episode:
        message["episode"] = episode.to_protocol_dict()
    await websocket.send_json(message)


async def auto_generate_story_media(story_id: str, story: Any) -> None:
    """Auto-generate illustrations and animations for a story.

    Runs as a background task so it doesn't block the WebSocket session.
    """
    try:
        from .story_pages import split_story_into_pages
        from .illustration_generator import IllustrationGenerator
        from .animation_generator import AnimationGenerator
        from .media_storage import (
            save_illustration,
            save_animation,
            get_illustration_path,
            get_animation_path,
        )

        pages = split_story_into_pages(story.content)
        illustration_gen = IllustrationGenerator()
        animation_gen = AnimationGenerator()

        for page_data in pages:
            page_num = page_data["page_number"]
            page_text = page_data["text"]

            existing_path = get_illustration_path(story_id, page_num)
            if existing_path:
                logger.info("AUTO_MEDIA: Illustration already exists page=%s", page_num)
                if not get_animation_path(story_id, page_num):
                    with open(existing_path, "rb") as f:
                        img_bytes = f.read()
                    try:
                        video_bytes = await animation_gen.animate_illustration(img_bytes, page_text, 4)
                        if video_bytes:
                            save_animation(story_id, page_num, video_bytes)
                            logger.info("AUTO_MEDIA: Generated animation page=%s", page_num)
                    except Exception as e:
                        log_sanitized_exception(
                            logger,
                            f"AUTO_MEDIA: Animation failed page={page_num}",
                            e,
                        )
                continue

            try:
                image_bytes = await illustration_gen.generate_illustration(
                    page_text=page_text,
                    story_title=story.title,
                )
                if image_bytes:
                    save_illustration(story_id, page_num, image_bytes)
                    logger.info("AUTO_MEDIA: Generated illustration page=%s", page_num)
                    try:
                        video_bytes = await animation_gen.animate_illustration(image_bytes, page_text, 4)
                        if video_bytes:
                            save_animation(story_id, page_num, video_bytes)
                            logger.info("AUTO_MEDIA: Generated animation page=%s", page_num)
                    except Exception as e:
                        log_sanitized_exception(
                            logger,
                            f"AUTO_MEDIA: Animation failed page={page_num}",
                            e,
                        )
            except Exception as e:
                log_sanitized_exception(
                    logger,
                    f"AUTO_MEDIA: Illustration failed page={page_num}",
                    e,
                )

    except Exception as e:
        log_sanitized_exception(logger, "AUTO_MEDIA: Media generation failed", e)


# =========================================================================
# ReadingSession
# =========================================================================

class ReadingSession:
    """Manages all state and logic for a single WebSocket reading session.

    Replaces the former closure-based handler in main.py. All mutable
    session state lives as instance attributes; all nested functions are
    now methods. The nonlocal keyword is no longer needed.
    """

    MIN_INTERVENTION_INTERVAL = 10.0  # Seconds between interventions (tuned from real-kid testing)
    CLIENT_REALTIME_ACK_TIMEOUT_SECONDS = 1.0

    def __init__(
        self,
        websocket: WebSocket,
        story: Any,
        session_id: str,
        settings: Settings,
        tutor_agent: TutorAgent,
        child_age: Optional[int],
        stable_subject: Optional[str] = None,
        *,
        scorer: StreamingScorer | None = None,
        progress_lease: ReadingLease | None = None,
    ) -> None:
        # Injected dependencies (immutable for session lifetime)
        self._ws = websocket
        self._story = story
        self._session_id = session_id
        self._settings = settings
        self._tutor_agent = tutor_agent
        self._child_age = child_age
        self._stable_subject = stable_subject or session_id
        self._progress_lease = progress_lease
        self._progress_checkpoint = progress_lease.checkpoint if progress_lease else None
        self._progress_lock = asyncio.Lock()
        self._next_progress_heartbeat = time.monotonic() + 5

        # Session state
        self._session_state = SessionState(story_id=story.id, words=story.words)
        if progress_lease:
            self._session_state.current_index = progress_lease.checkpoint.current_index
            self._session_state.word_attempts = dict(progress_lease.word_attempts)
        self._scorer = scorer or StreamingScorer()
        self._azure_service = get_azure_service()
        self._tutor_memory = TutorSessionMemory()
        self._phoneme_history = PhonemeHistory()
        self._asr_replay: Optional[AsrReplayRecorder] = None
        if settings.enable_asr_replay_recording:
            self._asr_replay = AsrReplayRecorder(
                session_id=session_id,
                base_dir=settings.asr_replay_dir,
            )

        # Realtime provider (feature-flagged)
        self._realtime_manager = None
        self._realtime_rollout_eligible = is_realtime_rollout_eligible(
            settings,
            self._stable_subject,
        )
        if self._realtime_rollout_eligible:
            self._realtime_manager = create_realtime_provider(
                settings,
                stable_subject=self._stable_subject,
            )

        # Mutable control state
        self._brain_mode = TutorBrainMode.REGULAR
        self._is_tutor_speaking = False
        self._client_realtime_active = False
        self._client_realtime_end_handled = True
        self._client_realtime_context: Optional[TutoringContext] = None
        self._client_realtime_started_at = 0.0
        self._client_realtime_started_monotonic = 0.0
        self._client_realtime_configuration_ms: Optional[float] = None
        self._client_realtime_interrupt_started_monotonic = 0.0
        self._client_realtime_interrupt_expected = False
        self._client_realtime_trace_emitted = False
        self._client_realtime_stop_task: Optional[asyncio.Task[None]] = None
        self._is_recording = False
        self._last_intervention_time = 0.0
        self._tutor_task: Optional[asyncio.Task] = None
        self._active_episode: Optional[TutoringEpisode] = None
        self._last_word_index: int = self._session_state.current_index
        self._word_start_time: float = time.time()
        self._regular_interventions: Dict[int, Dict[str, Any]] = {}
        self._session_closing = False
        self._audio_task: asyncio.Task[None] | None = None
        self._hesitation_task: asyncio.Task[None] | None = None
        self._realtime_stop_task: asyncio.Task[None] | None = None
        self._audio_pending = False
        self._audio_generation = 0
        self._realtime_manually_advanced = False

        # Mark initial word start for Azure audio isolation
        self._scorer.mark_word_start()

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    def _checkpoint_payload(self) -> dict[str, Any]:
        checkpoint = getattr(self, "_progress_checkpoint", None)
        return {"checkpoint": checkpoint.to_dict()} if checkpoint else {}

    async def _fail_progress(self, code: str) -> None:
        self._is_recording = False
        self._session_closing = True
        self._audio_generation += 1
        try:
            await self._ws.send_json({
                "type": "error", "code": code,
                "message": "Reading is paused. Reconnect to your last saved place.",
                **self._checkpoint_payload(),
            })
        finally:
            await self._ws.close(code=4409)

    async def _record_reading_outcome(
        self, kind: OutcomeKind, word_index: int, attempts_count: int = 0,
    ) -> bool:
        lease = getattr(self, "_progress_lease", None)
        if lease is None:
            return True
        try:
            async with self._progress_lock:
                self._progress_checkpoint = await asyncio.to_thread(
                    record_outcome, lease, event_id=str(uuid.uuid4()), word_index=word_index,
                    kind=kind, attempts_count=attempts_count,
                )
            return True
        except ProgressConflict as exc:
            if kind == "help" and exc.code == "stale_position":
                return False
            await self._fail_progress(exc.code)
        except Exception as exc:
            log_sanitized_exception(logger, "Reading checkpoint failed", exc)
            await self._fail_progress("save_failed")
        return False

    async def _renew_progress(self, *, started: bool = False) -> bool:
        lease = getattr(self, "_progress_lease", None)
        if lease is None:
            return True
        try:
            async with self._progress_lock:
                self._progress_checkpoint = await asyncio.to_thread(renew_attempt, lease, started=started)
            self._next_progress_heartbeat = time.monotonic() + 5
            return True
        except ProgressConflict as exc:
            await self._fail_progress(exc.code)
        except Exception as exc:
            log_sanitized_exception(logger, "Reading lease renewal failed", exc)
            await self._fail_progress("save_failed")
        return False

    async def _emit_checkpoint(self) -> None:
        if getattr(self, "_progress_lease", None):
            await self._ws.send_json({"type": "checkpoint", **self._checkpoint_payload()})

    async def _deliver_tutor_action(self, response: Any, word_index: int) -> bool:
        if not await self._record_reading_outcome("help", word_index):
            return False
        if self._tutor_delivery_is_stale(word_index):
            return False
        await _send_tutor_action(self._ws, response, self._active_episode)
        await self._emit_checkpoint()
        return True

    async def _send_session_config(self) -> None:
        """Confirm the exact story before the client enables capture."""
        realtime_rollout_eligible = getattr(
            self,
            "_realtime_rollout_eligible",
            self._settings.enable_realtime_tutoring,
        )
        await self._ws.send_json({
            "type": "session_config",
            "story_id": self._story.id,
            "story_content": self._story.content,
            **self._checkpoint_payload(),
            **({"resume_token": self._progress_lease.resume_token} if getattr(self, "_progress_lease", None) else {}),
            "realtime_tutoring_enabled": realtime_rollout_eligible,
            "azure_pronunciation_enabled": self._settings.azure_pronunciation_enabled,
            "realtime_client_side": (
                self._settings.realtime_client_side
                and realtime_rollout_eligible
            ),
            "realtime_rollout_stage": self._settings.realtime_rollout_stage,
            "realtime_experiment_stage": self._settings.realtime_experiment_stage,
        })

    async def run(self) -> None:
        """Main session loop. Call this from the WebSocket route handler."""
        logger.info("Session %s started", self._session_id)

        if self._azure_service:
            logger.info("Azure Pronunciation Assessment enabled for session %s", self._session_id)
        if self._realtime_manager:
            logger.info("Realtime Tutoring Mode enabled for session %s (provider: openai)", self._session_id)

        try:
            await self._send_session_config()
            while not getattr(self, "_session_closing", False):
                if getattr(self, "_progress_lease", None) and time.monotonic() >= self._next_progress_heartbeat:
                    if not await self._renew_progress():
                        break
                try:
                    message = await asyncio.wait_for(self._ws.receive_json(), timeout=0.5)
                except asyncio.TimeoutError:
                    if self._hesitation_task is None or self._hesitation_task.done():
                        self._hesitation_task = asyncio.create_task(self._run_hesitation_check())
                    continue

                should_break = await self._handle_message(message)
                if should_break:
                    break

        except WebSocketDisconnect:
            logger.info("Session %s disconnected", self._session_id)
        except Exception as e:
            log_sanitized_exception(
                logger,
                f"Error in session {self._session_id}",
                e,
            )
            try:
                await self._ws.send_json({"type": "error", "message": "An error occurred. Please try again."})
            except Exception as send_error:
                log_sanitized_exception(
                    logger,
                    f"Session {self._session_id}: failed to send bounded error",
                    send_error,
                )
            try:
                await self._ws.close()
            except Exception as close_error:
                log_sanitized_exception(
                    logger,
                    f"Session {self._session_id}: WebSocket close failed",
                    close_error,
                )
        finally:
            self._session_closing = True
            background_tasks = [
                task for name in ("_audio_task", "_hesitation_task", "_realtime_stop_task")
                if (task := getattr(self, name, None)) is not None
            ]
            for task in background_tasks:
                task.cancel()
            await asyncio.gather(*background_tasks, return_exceptions=True)
            if self._tutor_task:
                if not self._tutor_task.done():
                    self._tutor_task.cancel()
                await asyncio.gather(self._tutor_task, return_exceptions=True)
            if (
                getattr(self, "_client_realtime_active", False)
                and not getattr(self, "_client_realtime_end_handled", True)
            ):
                await self._on_realtime_end(
                    False,
                    "session_cleanup",
                    "none",
                    error_override="client_transport_error",
                )
            if self._realtime_manager and self._realtime_manager.is_active:
                try:
                    await self._realtime_manager.end_session("session_cleanup")
                except Exception as cleanup_error:
                    log_sanitized_exception(
                        logger,
                        f"Session {self._session_id}: Realtime cleanup failed",
                        cleanup_error,
                    )
            if getattr(self, "_progress_lease", None):
                try:
                    await asyncio.to_thread(release_attempt, self._progress_lease)
                except Exception as exc:
                    log_sanitized_exception(logger, "Reading lease cleanup failed", exc)

    # ------------------------------------------------------------------
    # Message dispatch
    # ------------------------------------------------------------------

    async def _handle_message(self, message: Dict[str, Any]) -> bool:
        """Dispatch a single WebSocket message. Returns True to break the loop."""
        msg_type = message.get("type")

        if msg_type == "start_recording":
            if self._session_state.complete or not await self._renew_progress(started=True):
                return False
            self._is_recording = True
            logger.info("Recording started")
            self._session_state.last_activity_time = time.time()
            self._is_tutor_speaking = False
            await self._emit_checkpoint()

        elif msg_type == "stop_recording":
            self._is_recording = False
            self._audio_generation += 1
            self._audio_pending = False
            self._scorer.clear_buffer_for_new_word()
            if self._hesitation_task and not self._hesitation_task.done():
                self._hesitation_task.cancel()
            logger.info("Recording stopped")
            if self._tutor_task and not self._tutor_task.done():
                self._tutor_task.cancel()
            if self._brain_mode == TutorBrainMode.REALTIME:
                if self._client_realtime_active:
                    await self._request_client_realtime_stop(
                        success=False,
                        reason="recording_stopped",
                        success_source="none",
                        measure_interruption=False,
                    )
                elif self._realtime_manager:
                    await self._realtime_manager.end_session("recording_stopped")
                    self._brain_mode = TutorBrainMode.REGULAR

        elif msg_type == "tutor_playback":
            playing = bool(message.get("playing", False))
            self._is_tutor_speaking = playing
            self._session_state.last_activity_time = time.time()
            if not playing and self._tutor_memory.response_window:
                self._tutor_memory.activate_response_window()
                logger.info("RESPONSE_WINDOW: Activated (tutor audio ended)")

        elif msg_type == "client_realtime_started":
            if self._settings.realtime_client_side and self._brain_mode == TutorBrainMode.REALTIME:
                self._client_realtime_active = True
                if self._client_realtime_configuration_ms is None:
                    self._client_realtime_configuration_ms = max(
                        0.0,
                        (
                            time.perf_counter()
                            - self._client_realtime_started_monotonic
                        )
                        * 1000,
                    )
                self._session_state.last_activity_time = time.time()
                logger.info("CLIENT REALTIME: WebRTC session acknowledged")

        elif msg_type == "client_realtime_tool":
            if self._client_realtime_active and self._brain_mode == TutorBrainMode.REALTIME:
                tool_name = str(message.get("name", ""))
                tool_args = message.get("args")
                if tool_name in _REALTIME_TOOL_NAMES and isinstance(tool_args, dict):
                    if tool_name == "end_tutoring_session":
                        # The separate, exactly-once client_realtime_end lifecycle message
                        # owns session closure; a session-control call is never a UI action.
                        return False
                    try:
                        validated_args = validate_tutor_tool_arguments(
                            tool_name,
                            dict(tool_args),
                            target_word=self._session_state.expected_word(),
                        )
                    except TutorDecisionSemanticError:
                        logger.warning(
                            "CLIENT REALTIME: Rejected invalid tool name=%s",
                            tool_name,
                        )
                        return False
                    await self._on_realtime_tool_call(tool_name, validated_args)

        elif msg_type == "client_realtime_end":
            if self._client_realtime_active and not self._client_realtime_end_handled:
                success_source = _content_free_realtime_success_source(
                    str(message.get("success_source", "none"))
                )
                metrics, metrics_error = self._parse_client_realtime_metrics(message)
                await self._on_realtime_end(
                    bool(message.get("success", False)),
                    _content_free_realtime_end_reason(str(message.get("reason", "client_end"))),
                    success_source,
                    client_metrics=metrics,
                    error_override=metrics_error,
                )

        elif msg_type == "manual_advance":
            await self._handle_manual_advance(message)

        elif msg_type == "request_help":
            requested_index = message.get("currentIndex")
            if (
                type(requested_index) is int
                and requested_index == self._session_state.current_index
                and (self._hesitation_task is None or self._hesitation_task.done())
                and (self._tutor_task is None or self._tutor_task.done())
            ):
                self._hesitation_task = asyncio.create_task(self._run_hesitation_check(requested=True))

        elif msg_type == "audio_chunk":
            await self._handle_audio_chunk(message)

        elif msg_type == "audio_commit":
            pass

        elif msg_type == "end_session":
            logger.info(f"Session {self._session_id}: End session requested")
            return True

        return False

    async def _handle_manual_advance(self, message: Dict[str, Any]) -> None:
        """Advance the displayed word once and discard its listening/coaching state."""
        requested_index = message.get("currentIndex")
        advanced = (
            type(requested_index) is int
            and requested_index == self._session_state.current_index
            and self._is_recording
            and not self._session_closing
            and not self._session_state.complete
        )
        if advanced:
            self._close_regular_intervention(requested_index, recovered=False)
            self._session_state.advance_manually()
            self._audio_generation += 1
            self._audio_pending = False
            self._scorer.clear_buffer_for_new_word()
            self._last_word_index = self._session_state.current_index
            self._word_start_time = time.time()
            self._tutor_memory.clear_active()
            self._tutor_memory.close_response_window("manual_advance")
            self._active_episode = None
            if self._tutor_task and not self._tutor_task.done():
                self._tutor_task.cancel()
            self._realtime_manually_advanced = True
            if self._hesitation_task and not self._hesitation_task.done():
                self._hesitation_task.cancel()
            self._brain_mode = TutorBrainMode.REGULAR
            # Playback acknowledgements still own echo suppression until audio stops.
            if self._asr_replay:
                self._asr_replay.record_decision(
                    word_index=requested_index,
                    expected_word=self._story.words[requested_index],
                    decision="manual_advance",
                    attempts=self._session_state.word_attempts.get(requested_index, 0),
                )
            logger.info("Manual advance to word_index=%s", self._last_word_index)

        if advanced and not await self._record_reading_outcome("manual", requested_index):
            return
        await self._ws.send_json({
            "type": "manual_progress",
            "currentIndex": self._progress_checkpoint.current_index if self._progress_checkpoint else self._session_state.current_index,
            "complete": self._progress_checkpoint.complete if self._progress_checkpoint else self._session_state.complete,
            "advanced": advanced,
            **self._checkpoint_payload(),
        })
        if advanced and self._client_realtime_active:
            await self._request_client_realtime_stop(
                success=False, reason="manual", success_source="none", measure_interruption=False,
            )
        if advanced and self._realtime_manager and self._realtime_manager.is_active:
            if self._realtime_stop_task is None or self._realtime_stop_task.done():
                self._realtime_stop_task = asyncio.create_task(self._stop_realtime_after_manual())

    async def _stop_realtime_after_manual(self) -> None:
        try:
            await self._realtime_manager.end_session("manual")
        except Exception as exc:
            log_sanitized_exception(logger, "Manual advance: Realtime cleanup failed", exc)

    # ------------------------------------------------------------------
    # Hesitation detection (periodic timeout)
    # ------------------------------------------------------------------

    async def _run_hesitation_check(self, *, requested: bool = False) -> None:
        try:
            await self._check_hesitation(requested=requested)
        except Exception as exc:
            log_sanitized_exception(logger, "Session hesitation check failed", exc)

    async def _check_hesitation(self, *, requested: bool = False) -> None:
        """Periodic check: detect if the child is stuck on a word."""
        if not (
            self._is_recording
            and not self._is_tutor_speaking
            and not self._session_state.complete
            and self._brain_mode == TutorBrainMode.REGULAR
        ):
            return

        elapsed = time.time() - self._session_state.last_activity_time
        time_since_last = time.time() - self._last_intervention_time

        if requested and time_since_last < 1.5:
            return
        if not requested and not (elapsed > 8.0 and time_since_last > self.MIN_INTERVENTION_INTERVAL):
            return

        # Grace period: don't trigger if just arrived at this word
        time_on_word = time.time() - self._word_start_time
        if not requested and time_on_word < 6.0:
            logger.debug(f"Hesitation detected but within grace period (time_on_word={time_on_word:.1f}s)")
            return

        logger.info(f"Hesitation detected (elapsed: {elapsed:.1f}s, time_on_word: {time_on_word:.1f}s)")
        self._last_intervention_time = time.time()

        expected = self._session_state.expected_word()
        attempts = self._session_state.get_attempts_for_current()

        logger.info(
            "TUTOR INVOCATION (Hesitation): word_index=%s attempts=%s word_attempts_state=%s",
            self._session_state.current_index,
            attempts,
            dict(self._session_state.word_attempts),
        )

        tutor_params = {
            "word": expected,
            "word_index": self._session_state.current_index,
            "correct": False,
            "attempts": attempts,
            "transcript": "(Help requested)" if requested else "(Silence/Hesitation)",
            "story_context": f"Reading story: {self._story.title}",
            "error_type": "Hesitation" if attempts == 0 else "Struggle",
        }

        # Azure insights if struggling
        azure_insights = None
        if attempts >= 2 and not (self._brain_mode == TutorBrainMode.REALTIME and self._settings.realtime_disable_azure):
            azure_insights = await self._get_azure_insights(expected)
            if self._tutor_delivery_is_stale(tutor_params["word_index"]) or not self._is_recording:
                return

            if azure_insights:
                self._phoneme_history.record_azure(expected, azure_insights)

            # Episode management
            if not self._active_episode or self._active_episode.word_index != self._session_state.current_index:
                self._active_episode = create_phonics_episode(
                    word_index=self._session_state.current_index,
                    expected_word=expected,
                    azure_insights=azure_insights,
                )
            elif self._active_episode and azure_insights:
                should_exit, exit_reason = should_exit_episode(
                    self._active_episode, word_correct=False, azure_current=azure_insights,
                )
                if should_exit and "azure" in exit_reason.lower():
                    logger.info(f"EPISODE {self._active_episode.episode_id}: exit due to {exit_reason}")
                    self._active_episode.azure_final = azure_insights
                    self._active_episode = None
                    await self._ws.send_json({
                        "type": "tutor_action",
                        "action": "celebrate_improvement",
                        "payload": {
                            "message": "Great job! You're getting better at that sound!",
                            "reason": exit_reason,
                        },
                    })

        # Try realtime mode for struggling readers
        time_on_word = time.time() - self._word_start_time
        tutor_busy = self._tutor_task is not None and not self._tutor_task.done()
        if attempts >= 2 and self._realtime_manager and time_on_word > 6.0 and not tutor_busy:
            started = await self._start_realtime(expected, azure_insights)
            if started:
                return  # Switched to realtime brain

        # Regular brain handles this
        if self._tutor_task and not self._tutor_task.done():
            self._tutor_task.cancel()
        self._tutor_task = asyncio.create_task(self._run_tutor_decision(tutor_params, azure_insights))

    # ------------------------------------------------------------------
    # Tutor invocation (regular brain)
    # ------------------------------------------------------------------

    def _record_regular_intervention(
        self,
        word_index: int,
        metadata: Dict[str, Any] | None,
    ) -> None:
        """Track the latest delivered Regular intervention without retaining content."""

        if not metadata or not metadata.get("event_id"):
            return
        self._close_regular_intervention(word_index, recovered=False)
        self._regular_interventions[word_index] = dict(metadata)

    def _close_regular_intervention(self, word_index: int, *, recovered: bool) -> None:
        """Emit one local-scorer outcome or leave an unobserved intervention censored."""

        metadata = self._regular_interventions.pop(word_index, None)
        if not metadata or not should_sample(self._settings, self._stable_subject):
            return
        try:
            emit_model_trace(
                _regular_outcome_trace(
                    metadata,
                    settings=self._settings,
                    stable_subject=self._stable_subject,
                    recovered=recovered,
                )
            )
        except Exception as exc:
            log_sanitized_exception(
                logger,
                "Regular intervention outcome telemetry failed",
                exc,
            )

    def _tutor_delivery_is_stale(self, word_index: int) -> bool:
        """Reject delivery after session/task cancellation or word advancement."""

        if getattr(self, "_session_closing", False):
            return True
        if word_index != self._session_state.current_index:
            return True
        task = asyncio.current_task()
        cancelling = getattr(task, "cancelling", None) if task else None
        return bool(cancelling and cancelling() > 0)

    async def _run_tutor_decision(self, params: Dict[str, Any], azure_insights: Optional[WordAssessment] = None) -> None:
        """Full LLM tutor invocation (regular brain)."""
        if self._brain_mode != TutorBrainMode.REGULAR:
            logger.info(f"Regular tutor decision skipped - brain mode is {self._brain_mode.value}")
            return

        try:
            word_index = int(params.get("word_index", -1))
            expected_word = str(params.get("word", ""))
            if word_index != self._session_state.current_index:
                return

            if azure_insights:
                self._phoneme_history.record_azure(expected_word, azure_insights)

            tools_used = self._tutor_memory.tools_used_for(word_index)
            memory_summary = self._tutor_memory.prompt_summary(word_index=word_index, expected_word=expected_word)
            phoneme_summary = self._phoneme_history.get_session_summary()

            policy_decision = None
            if (
                self._settings.regular_tutor_policy_version
                == REGULAR_TUTOR_POLICY_CANDIDATE_V1
            ):
                policy_decision = choose_regular_tutor_policy(
                    memory=self._tutor_memory,
                    word_index=word_index,
                    expected_word=expected_word,
                    attempts=int(params.get("attempts", 0)),
                    error_type=str(params.get("error_type", "None")),
                    child_age=self._child_age,
                    azure_insights=azure_insights,
                )
            if policy_decision is not None and not policy_decision.provider_call_required:
                if policy_decision.selected_tool is None:
                    logger.info(
                        "Regular candidate policy returned defensive no-op reason=%s",
                        policy_decision.reason_code,
                    )
                    return
                response = await self._tutor_agent.execute_policy_direct(
                    policy_decision,
                    attempts=int(params.get("attempts", 0)),
                    error_type=str(params.get("error_type", "None")),
                    child_age=self._child_age,
                    routing_subject=self._stable_subject,
                )
            else:
                response = await self._tutor_agent.decide(
                    **params,
                    memory_summary=memory_summary,
                    azure_insights=azure_insights,
                    phoneme_history_summary=phoneme_summary,
                    tools_used_this_word=tools_used,
                    child_age=self._child_age,
                    routing_subject=self._stable_subject,
                    policy_decision=policy_decision,
                )

            if self._brain_mode != TutorBrainMode.REGULAR:
                logger.info(f"Regular tutor response discarded - brain mode changed to {self._brain_mode.value}")
                return

            if response and self._tutor_delivery_is_stale(word_index):
                logger.info("Regular tutor response discarded after lifecycle change")
                return

            if response:
                self._tutor_memory.record(
                    word_index=word_index,
                    expected_word=expected_word,
                    tool_name=response.type,
                    reason=(
                        policy_decision.reason_code
                        if policy_decision is not None
                        else f"LLM_Decision: tool={response.type}"
                    ),
                )
                try:
                    self._tutor_memory.set_active_from_response(
                        word_index=word_index,
                        expected_word=expected_word,
                        tool_name=response.type,
                        payload=response.payload or {},
                    )
                except Exception:
                    self._tutor_memory.clear_active()

                self._tutor_memory.open_response_window(
                    tool_name=response.type,
                    word_index=word_index,
                    expected_word=expected_word,
                    payload=response.payload or {},
                )

                logger.info(f"Sending tutor response: tool={response.type}")
                if await self._deliver_tutor_action(response, word_index):
                    self._record_regular_intervention(word_index, response.model_metadata)
        except asyncio.CancelledError:
            logger.info("Tutor task cancelled (User likely corrected themselves)")
        except Exception as e:
            log_sanitized_exception(logger, "Error in tutor task", e)

    async def _run_tutor_forced(
        self,
        params: Dict[str, Any],
        *,
        forced_tool: str,
        decision_reason: str,
        extra_memory: str = "",
    ) -> None:
        """Forced-tool tutor step for coaching episodes."""
        if self._brain_mode != TutorBrainMode.REGULAR:
            logger.info(f"Regular tutor forced skipped - brain mode is {self._brain_mode.value}")
            return

        try:
            word_index = int(params.get("word_index", -1))
            expected_word = str(params.get("word", ""))
            if word_index != self._session_state.current_index:
                return

            tools_used = self._tutor_memory.tools_used_for(word_index)
            phoneme_summary = self._phoneme_history.get_session_summary()
            base_summary = self._tutor_memory.prompt_summary(word_index=word_index, expected_word=expected_word)
            memory_summary = base_summary + (f"\n{extra_memory}" if extra_memory else "")

            policy_decision = None
            if (
                self._settings.regular_tutor_policy_version
                == REGULAR_TUTOR_POLICY_CANDIDATE_V1
            ):
                policy_decision = choose_regular_tutor_policy(
                    memory=self._tutor_memory,
                    word_index=word_index,
                    expected_word=expected_word,
                    attempts=int(params.get("attempts", 0)),
                    error_type=str(params.get("error_type", "ResponseMatched")),
                    child_age=self._child_age,
                    decision_context=TutorDecisionContext.COACH_PROGRESS,
                )
            if policy_decision is not None and not policy_decision.provider_call_required:
                response = await self._tutor_agent.execute_policy_direct(
                    policy_decision,
                    attempts=int(params.get("attempts", 0)),
                    error_type=str(params.get("error_type", "ResponseMatched")),
                    child_age=self._child_age,
                    routing_subject=self._stable_subject,
                )
            else:
                response = await self._tutor_agent.decide(
                    **params,
                    forced_tool=forced_tool if policy_decision is None else None,
                    memory_summary=memory_summary,
                    decision_reason=decision_reason,
                    phoneme_history_summary=phoneme_summary,
                    tools_used_this_word=tools_used,
                    child_age=self._child_age,
                    routing_subject=self._stable_subject,
                    policy_decision=policy_decision,
                )

            if self._brain_mode != TutorBrainMode.REGULAR:
                logger.info(f"Regular tutor forced response discarded - brain mode changed to {self._brain_mode.value}")
                return

            if response and self._tutor_delivery_is_stale(word_index):
                logger.info(
                    "Regular forced tutor response discarded after lifecycle change"
                )
                return

            if response:
                self._tutor_memory.record(
                    word_index=word_index,
                    expected_word=expected_word,
                    tool_name=response.type,
                    reason=(
                        policy_decision.reason_code
                        if policy_decision is not None
                        else decision_reason
                    ),
                )
                try:
                    self._tutor_memory.set_active_from_response(
                        word_index=word_index,
                        expected_word=expected_word,
                        tool_name=response.type,
                        payload=response.payload or {},
                    )
                except Exception:
                    self._tutor_memory.clear_active()

                self._tutor_memory.open_response_window(
                    tool_name=response.type,
                    word_index=word_index,
                    expected_word=expected_word,
                    payload=response.payload or {},
                )

                logger.info(f"Sending forced tutor response: tool={response.type}")
                if await self._deliver_tutor_action(response, word_index):
                    self._record_regular_intervention(word_index, response.model_metadata)
        except asyncio.CancelledError:
            logger.info("Tutor forced task cancelled")
        except Exception as e:
            log_sanitized_exception(logger, "Error in forced tutor task", e)

    # ------------------------------------------------------------------
    # Azure pronunciation assessment
    # ------------------------------------------------------------------

    async def _get_azure_insights(self, expected_word: str) -> Optional[WordAssessment]:
        """Get Azure pronunciation assessment with timeout. Never raises."""
        if not self._azure_service:
            return None
        try:
            audio_bytes = self._scorer.get_word_audio_bytes(max_seconds=5.0)
            if not audio_bytes or len(audio_bytes) < 3200:
                logger.warning("Insufficient audio for Azure assessment")
                return None
            settings = get_settings()
            result = await asyncio.wait_for(
                self._azure_service.assess(audio_bytes, expected_word),
                timeout=settings.azure_timeout_seconds,
            )
            return result
        except asyncio.TimeoutError:
            logger.warning("Azure assessment timed out")
            return None
        except Exception as e:
            logger.warning("Azure assessment failed: %s", type(e).__name__)
            return None

    # ------------------------------------------------------------------
    # Realtime brain management
    # ------------------------------------------------------------------

    def _parse_client_realtime_metrics(
        self,
        message: Dict[str, Any],
    ) -> tuple[ClientRealtimeMetricsPayload, str]:
        raw_metrics = message.get("metrics")
        if raw_metrics is None:
            logger.warning("CLIENT REALTIME: Missing content-free metrics payload")
            return ClientRealtimeMetricsPayload(), "client_metrics_missing"
        try:
            return ClientRealtimeMetricsPayload.model_validate(raw_metrics), ""
        except ValidationError:
            logger.warning("CLIENT REALTIME: Rejected invalid metrics payload")
            return ClientRealtimeMetricsPayload(), "client_metrics_invalid"

    def _emit_client_realtime_trace(
        self,
        *,
        metrics: ClientRealtimeMetricsPayload,
        success: bool,
        reason: str,
        success_source: RealtimeSuccessSource,
        interruption_stop_ms: float | None,
        error_override: str,
    ) -> None:
        if self._client_realtime_trace_emitted:
            return
        self._client_realtime_trace_emitted = True
        context = self._client_realtime_context
        if context is None or not should_sample(self._settings, self._session_id):
            return
        variant = resolve_realtime_variant(self._settings, self._stable_subject)
        emit_model_trace(
            _client_realtime_episode_trace(
                metrics=metrics,
                context=context,
                variant=variant,
                settings=self._settings,
                session_id=self._session_id,
                request_started_at=self._client_realtime_started_at,
                session_start_ms=self._client_realtime_configuration_ms,
                interruption_stop_ms=interruption_stop_ms,
                interruption_expected=self._client_realtime_interrupt_expected,
                success=success,
                reason=reason,
                success_source=success_source,
                error_override=error_override,
            )
        )

    async def _client_realtime_stop_timeout(
        self,
        success: bool,
        reason: str,
        success_source: RealtimeSuccessSource,
    ) -> None:
        try:
            await asyncio.sleep(self.CLIENT_REALTIME_ACK_TIMEOUT_SECONDS)
            if self._client_realtime_active and not self._client_realtime_end_handled:
                logger.warning("CLIENT REALTIME: Stop acknowledgement timed out")
                await self._on_realtime_end(
                    success,
                    reason,
                    success_source,
                    error_override="client_interrupt_ack_timeout",
                )
        except asyncio.CancelledError:
            raise
        finally:
            if self._client_realtime_stop_task is asyncio.current_task():
                self._client_realtime_stop_task = None

    async def _request_client_realtime_stop(
        self,
        *,
        success: bool,
        reason: str,
        success_source: RealtimeSuccessSource,
        measure_interruption: bool,
    ) -> None:
        if not self._client_realtime_active or self._client_realtime_end_handled:
            return
        if measure_interruption:
            self._client_realtime_interrupt_expected = True
            self._client_realtime_interrupt_started_monotonic = time.perf_counter()
        try:
            await self._ws.send_json({
                "type": "client_realtime_interrupt",
                "reason": reason,
            })
        except Exception as exc:
            log_sanitized_exception(
                logger,
                "CLIENT REALTIME: Failed to request browser stop",
                exc,
                level=logging.WARNING,
            )
            await self._on_realtime_end(
                success,
                reason,
                success_source,
                error_override="client_transport_error",
            )
            return

        if self._client_realtime_stop_task and not self._client_realtime_stop_task.done():
            self._client_realtime_stop_task.cancel()
        self._client_realtime_stop_task = asyncio.create_task(
            self._client_realtime_stop_timeout(success, reason, success_source)
        )

    async def _start_realtime(self, expected_word: str, azure_insights: Optional[WordAssessment]) -> bool:
        """Spin up a Realtime API session for conversational tutoring."""
        if not self._realtime_manager:
            return False
        if self._realtime_stop_task and not self._realtime_stop_task.done():
            return False

        if self._brain_mode == TutorBrainMode.REALTIME and (
            self._client_realtime_active or self._realtime_manager.is_active
        ):
            logger.debug("REALTIME: Session already active")
            return True

        self._close_regular_intervention(
            self._session_state.current_index,
            recovered=False,
        )
        logger.info("Switching to REALTIME tutor brain")
        word_index = self._session_state.current_index
        if not await self._record_reading_outcome("help", word_index):
            return False
        if self._tutor_delivery_is_stale(word_index):
            return False
        self._brain_mode = TutorBrainMode.REALTIME
        self._realtime_manually_advanced = False

        if self._tutor_task and not self._tutor_task.done():
            self._tutor_task.cancel()
            logger.info("Cancelled regular brain task")

        # Build tutoring context
        tools_used = self._tutor_memory.tools_used_for(self._session_state.current_index)
        phoneme_summary = self._phoneme_history.get_session_summary()

        context = TutoringContext(
            word=expected_word,
            word_index=self._session_state.current_index,
            attempts=self._session_state.get_attempts_for_current(),
            azure_insights=azure_insights,
            phoneme_history_summary=phoneme_summary,
            tools_already_tried=tools_used,
            story_title=self._story.title,
            story_context=f"Reading story: {self._story.title}",
            age_band=age_band(self._child_age),
            word_type=telemetry_word_type(expected_word),
        )

        if self._settings.realtime_client_side:
            if self._client_realtime_stop_task and not self._client_realtime_stop_task.done():
                self._client_realtime_stop_task.cancel()
            self._client_realtime_stop_task = None
            self._client_realtime_active = True
            self._client_realtime_end_handled = False
            self._client_realtime_context = context
            self._client_realtime_started_at = time.time()
            self._client_realtime_started_monotonic = time.perf_counter()
            self._client_realtime_configuration_ms = None
            self._client_realtime_interrupt_started_monotonic = 0.0
            self._client_realtime_interrupt_expected = False
            self._client_realtime_trace_emitted = False
            await self._ws.send_json({
                "type": "realtime_mode_start",
                "client_side": True,
                "word": context.word,
                "word_index": context.word_index,
                "attempts": context.attempts,
                "phoneme_history_summary": context.phoneme_history_summary,
                "tools_already_tried": context.tools_already_tried,
                "story_title": context.story_title,
                "story_context": context.story_context,
            })
            logger.info("CLIENT REALTIME: Start requested word_index=%s", context.word_index)
            return True

        async def forward_if_current(
            callback: Callable[..., Awaitable[None]], *args: Any,
        ) -> None:
            if (
                self._brain_mode == TutorBrainMode.REALTIME
                and context.word_index == self._session_state.current_index
                and not self._session_closing
            ):
                await callback(*args)

        # Sync callback wrappers (realtime provider expects sync callables)
        def audio_cb(audio_bytes: bytes) -> None:
            asyncio.create_task(forward_if_current(self._on_realtime_audio, audio_bytes))

        def audio_done_cb() -> None:
            asyncio.create_task(forward_if_current(self._on_realtime_audio_done))

        def transcript_cb(text: str, is_final: bool) -> None:
            self._on_realtime_transcript(text, is_final)

        def tool_cb(name: str, args: Dict[str, Any]) -> None:
            asyncio.create_task(forward_if_current(self._on_realtime_tool_call, name, args))

        def end_cb(success: bool, reason: str, success_source: str) -> None:
            asyncio.create_task(self._on_realtime_end(success, reason, success_source))

        last_attempt_audio = self._scorer.get_word_audio_bytes(max_seconds=3.0)
        if last_attempt_audio:
            logger.info(f"REALTIME: Extracted {len(last_attempt_audio)//2} samples ({len(last_attempt_audio)//32}ms) of last attempt audio")
        else:
            logger.info("REALTIME: No prior audio to send - fresh session")

        started = await self._realtime_manager.start_session(
            context=context,
            on_audio_output=audio_cb,
            on_audio_done=audio_done_cb,
            on_transcript=transcript_cb,
            on_tool_call=tool_cb,
            on_session_end=end_cb,
            initial_audio_bytes=last_attempt_audio,
        )

        if (
            context.word_index != self._session_state.current_index
            or self._session_closing
            or not self._is_recording
        ):
            await self._realtime_manager.end_session("manual")
            return False

        if started:
            logger.info("REALTIME SESSION STARTED word_index=%s", context.word_index)
            await self._ws.send_json({
                "type": "realtime_mode_start",
                "client_side": False,
                "word": expected_word,
                "word_index": self._session_state.current_index,
            })
        else:
            logger.warning("Realtime session failed to start - reverting to REGULAR brain")
            self._brain_mode = TutorBrainMode.REGULAR

        return started

    async def _on_realtime_end(
        self,
        success: bool,
        reason: str,
        success_source: str = "none",
        *,
        client_metrics: ClientRealtimeMetricsPayload | None = None,
        error_override: str = "",
    ) -> None:
        """Handle end of Realtime tutoring session."""
        if getattr(self, "_realtime_manually_advanced", False):
            success, reason, success_source = False, "manual", "none"
        reason = _content_free_realtime_end_reason(reason)
        bounded_success_source = _content_free_realtime_success_source(success_source)
        if self._settings.realtime_client_side:
            if self._client_realtime_end_handled:
                return
            interruption_stop_ms = None
            if self._client_realtime_interrupt_started_monotonic > 0:
                interruption_stop_ms = max(
                    0.0,
                    (
                        time.perf_counter()
                        - self._client_realtime_interrupt_started_monotonic
                    )
                    * 1000,
                )
            metrics = client_metrics or ClientRealtimeMetricsPayload()
            if client_metrics is None and not error_override:
                error_override = "client_metrics_missing"
            self._emit_client_realtime_trace(
                metrics=metrics,
                success=success,
                reason=reason,
                success_source=bounded_success_source,
                interruption_stop_ms=interruption_stop_ms,
                error_override=error_override,
            )
            self._client_realtime_end_handled = True
            self._client_realtime_active = False
            self._client_realtime_interrupt_started_monotonic = 0.0
            stop_task = self._client_realtime_stop_task
            self._client_realtime_stop_task = None
            if (
                stop_task
                and stop_task is not asyncio.current_task()
                and not stop_task.done()
            ):
                stop_task.cancel()
                await asyncio.gather(stop_task, return_exceptions=True)
        logger.info("REALTIME SESSION ENDED: success=%s reason=%s", success, reason)

        logger.info("Switching back to REGULAR tutor brain")
        self._brain_mode = TutorBrainMode.REGULAR
        self._is_tutor_speaking = False

        try:
            await self._ws.send_json({
                "type": "realtime_mode_end",
                "success": success,
                "reason": reason,
                "success_source": bounded_success_source,
            })
        except Exception as e:
            log_sanitized_exception(
                logger,
                "REALTIME: Failed to send session_end to client",
                e,
                level=logging.WARNING,
            )
            return

        if reason == "asr_detected_correct":
            logger.info("Realtime session ended by ASR - word already advanced")
            return

        if success and reason == "word_correct":
            expected_word = self._session_state.expected_word()
            if expected_word:
                word_result = self._session_state.register_attempt(expected_word, in_active_episode=False)
                try:
                    await self._send_match_success(word_result, celebrate=False, success_source=bounded_success_source)
                except Exception as e:
                    log_sanitized_exception(
                        logger,
                        "REALTIME: Failed to send match_success",
                        e,
                        level=logging.WARNING,
                    )
                self._tutor_memory.clear_active()
                self._tutor_memory.close_response_window("realtime_success")

                if self._session_state.current_index != self._last_word_index:
                    self._last_word_index = self._session_state.current_index
                    self._scorer.mark_word_start()
                    self._word_start_time = time.time()

    # Thin realtime callbacks

    async def _on_realtime_audio(self, audio_bytes: bytes) -> None:
        """Forward audio from Realtime API to client."""
        self._is_tutor_speaking = True
        audio_b64 = base64.b64encode(audio_bytes).decode("ascii")
        await self._ws.send_json({
            "type": "realtime_audio",
            "audio": audio_b64,
            "format": "pcm16",
        })

    async def _on_realtime_audio_done(self) -> None:
        """Notify frontend that tutor finished speaking."""
        self._is_tutor_speaking = False
        logger.info("REALTIME: Tutor audio done - signaling frontend to resume audio")
        await self._ws.send_json({"type": "realtime_audio_done"})

    async def _on_realtime_tool_call(self, tool_name: str, args: Dict[str, Any]) -> None:
        """Forward tool calls from Realtime API to frontend."""
        await self._ws.send_json({
            "type": "tutor_action",
            "action": tool_name,
            "payload": args,
            "source": "realtime",
        })

    def _on_realtime_transcript(self, text: str, is_final: bool) -> None:
        """Record only content-free transcript metadata."""
        logger.info("REALTIME: Transcript received final=%s chars=%s", is_final, len(text))

    # ------------------------------------------------------------------
    # Audio chunk processing (the big method)
    # ------------------------------------------------------------------

    async def _handle_audio_chunk(self, message: Dict[str, Any]) -> None:
        """Capture audio while keeping the WebSocket available for control messages."""
        if not self._is_recording or self._session_state.complete:
            return

        if self._is_tutor_speaking:
            if self._asr_replay:
                self._asr_replay.record_decision(
                    word_index=self._session_state.current_index,
                    expected_word=self._session_state.expected_word() or "",
                    decision="ignored",
                    attempts=self._session_state.get_attempts_for_current(),
                    reason="tutor_speaking",
                )
            return

        # Realtime audio routing
        if self._brain_mode == TutorBrainMode.REALTIME and self._realtime_manager and self._realtime_manager.is_active:
            audio_bytes = base64.b64decode(message["data"])
            logger.debug(f"REALTIME AUDIO: Routing {len(audio_bytes)} bytes to Realtime API")
            await self._realtime_manager.send_audio(audio_bytes)
            if self._settings.realtime_disable_local_asr:
                return

        self._scorer.add_audio(message["data"])
        expected_raw = self._session_state.expected_word() if self._session_state.expected_word() else ""
        if self._asr_replay:
            self._asr_replay.record_audio_chunk(
                pcm_base64=message["data"],
                word_index=self._session_state.current_index,
                expected_word=expected_raw,
                total_samples_received=self._scorer.total_samples_received,
            )

        self._audio_pending = True
        if self._audio_task is None or self._audio_task.done():
            self._audio_task = asyncio.create_task(self._process_pending_audio())

    async def _process_pending_audio(self) -> None:
        """Run one inference at a time, coalescing newly arrived audio in the scorer."""
        try:
            while self._audio_pending and not self._session_closing:
                self._audio_pending = False
                await self._process_audio()
        except Exception as exc:
            log_sanitized_exception(logger, "Session audio processing failed", exc)
            await self._ws.close(code=1011)

    def _audio_result_is_stale(self, generation: int, word_index: int) -> bool:
        return (
            generation != self._audio_generation
            or word_index != self._session_state.current_index
            or not self._is_recording
            or self._is_tutor_speaking
            or self._session_closing
        )

    async def _process_audio(self) -> None:
        generation = self._audio_generation
        word_index = self._session_state.current_index
        expected_raw = self._session_state.expected_word()

        transcript_text, word_data = await self._scorer.get_transcript_data_async()
        if self._audio_result_is_stale(generation, word_index):
            return

        # Send transcription to frontend (skip during realtime to avoid conflicts)
        if transcript_text and self._brain_mode != TutorBrainMode.REALTIME:
            await self._ws.send_json({"type": "transcription_update", "text": transcript_text})
            if self._audio_result_is_stale(generation, word_index):
                return

        # Dual-layer filtering
        expected_clean = _strip_punctuation(expected_raw)
        already_read_words = set(_strip_punctuation(w) for w in self._story.words[:self._session_state.current_index])
        processed_floor = max(
            self._scorer.committed_sample_position,
            self._scorer.processed_sample_position,
        )

        current_word_data = [
            (w, abs_pos) for (w, abs_pos) in word_data
            if abs_pos > processed_floor
            and (_strip_punctuation(w) == expected_clean or _strip_punctuation(w) not in already_read_words)
        ]

        if self._asr_replay and (transcript_text or word_data):
            self._asr_replay.record_asr_result(
                word_index=self._session_state.current_index,
                expected_word=expected_raw,
                transcript=transcript_text,
                words_data=word_data,
                filtered_candidates=current_word_data,
                committed_sample_position=self._scorer.committed_sample_position,
                processed_sample_position=self._scorer.processed_sample_position,
                total_samples_received=self._scorer.total_samples_received,
                buffer_seconds=self._scorer.buffer.size(1) / 16000 if self._scorer.buffer.size(1) else 0.0,
            )

        if current_word_data:
            logger.debug(
                f"FILTER: committed={self._scorer.committed_sample_position}, "
                f"expected='{expected_clean}', passed={[(w, pos) for w, pos in current_word_data[:3]]}"
            )

        # Response window check (before word matching)
        current_word_data = await self._check_response_window(current_word_data)
        if self._audio_result_is_stale(generation, word_index):
            return

        # Word matching loop
        while current_word_data and not self._session_state.complete:
            if generation != self._audio_generation or not self._is_recording or self._session_closing:
                return
            expected_word = self._session_state.expected_word()
            if not expected_word:
                break

            # Try to match current expected word
            current_attempts = self._session_state.get_attempts_for_current()
            in_episode = self._active_episode is not None and self._active_episode.word_index == self._session_state.current_index
            threshold = self._scorer.match_threshold(
                expected_word=expected_word,
                attempts=current_attempts,
                in_episode=in_episode,
            )
            match_idx, score = self._scorer.find_match(
                current_word_data, expected_word,
                attempts=current_attempts, in_episode=in_episode,
            )

            if match_idx != -1:
                matched_word = current_word_data[match_idx][0]
                matched_word_index = self._session_state.current_index
                logger.info(
                    "Matched word word_index=%s score=%.2f",
                    self._session_state.current_index,
                    score,
                )
                if self._asr_replay:
                    self._asr_replay.record_decision(
                        word_index=self._session_state.current_index,
                        expected_word=expected_word,
                        decision="matched",
                        attempts=current_attempts,
                        threshold=threshold,
                        match_score=score,
                        spoken_word=matched_word,
                        spoken_abs_sample=current_word_data[match_idx][1],
                    )

                if self._tutor_task and not self._tutor_task.done():
                    self._tutor_task.cancel()
                    logger.info("Cancelled pending tutor task due to correct match")

                realtime_interrupt_needed = (
                    self._brain_mode == TutorBrainMode.REALTIME
                    and self._realtime_manager
                    and self._realtime_manager.is_active
                )
                client_realtime_interrupt_needed = (
                    self._brain_mode == TutorBrainMode.REALTIME
                    and self._client_realtime_active
                )
                if realtime_interrupt_needed or client_realtime_interrupt_needed:
                    logger.info(
                        "ASR detected correct word during realtime mode - advancing before interrupt"
                    )
                    self._brain_mode = TutorBrainMode.REGULAR

                self._close_regular_intervention(matched_word_index, recovered=True)
                word_result = self._session_state.register_correct_match(matched_word, score)
                self._tutor_memory.clear_active()
                self._tutor_memory.close_response_window("word_advanced")

                # Clear episode on word success
                if self._active_episode and self._active_episode.word_index == self._last_word_index:
                    logger.info(f"EPISODE {self._active_episode.episode_id}: ended - word correct")
                    self._active_episode = None

                matched_word_abs_sample = current_word_data[match_idx][1]
                self._scorer.commit_match(matched_word_abs_sample)
                self._scorer.clear_buffer_for_new_word()
                self._audio_pending = False
                self._last_word_index = self._session_state.current_index
                self._word_start_time = time.time()
                if not await self._send_match_success(word_result, celebrate=True):
                    return

                if realtime_interrupt_needed and self._realtime_manager:
                    await self._realtime_manager.interrupt_for_asr_success()
                elif client_realtime_interrupt_needed:
                    await self._request_client_realtime_stop(
                        success=True,
                        reason="asr_detected_correct",
                        success_source="local_asr",
                        measure_interruption=True,
                    )

                # Buffer was cleared for the new word. Do not process leftover
                # candidates from the old ASR snapshot against the next word.
                break

            # No match — error detection
            if len(current_word_data) > 0:
                spoken_word = current_word_data[0][0]
                spoken_abs_sample = current_word_data[0][1]

                # Phase B: segment repeat detection during active coaching
                active = self._tutor_memory.active
                if (
                    active
                    and active.word_index == self._session_state.current_index
                    and active.tool_name == "prompt_phonetic_sound"
                    and not active.sound_confirmed
                    and active.matches_sound_repeat(spoken_word)
                ):
                    logger.info("CoachLoop: confirmed prompted sound")
                    active.mark_progress()
                    self._scorer.commit_match(spoken_abs_sample)

                    self._last_intervention_time = time.time()
                    follow_params = {
                        "word": expected_word,
                        "word_index": self._session_state.current_index,
                        "correct": False,
                        "attempts": self._session_state.get_attempts_for_current(),
                        "transcript": spoken_word,
                        "story_context": f"Reading story: {self._story.title}",
                        "error_type": "InterventionProgress",
                    }
                    if self._tutor_task and not self._tutor_task.done():
                        self._tutor_task.cancel()
                    self._tutor_task = asyncio.create_task(
                        self._run_tutor_forced(
                            follow_params,
                            forced_tool="model_blending_assist",
                            decision_reason="PhaseB_CoachLoop: student repeated prompted sound; continue by blending into the whole word",
                            extra_memory=(
                                "The student successfully repeated the sound/segment you prompted. "
                                "Now help them blend the next parts and read the *whole* word. "
                                "Keep it brief and child-friendly."
                            ),
                        )
                    )
                    break

                if len(spoken_word) > 1:
                    in_episode = self._active_episode is not None and self._active_episode.word_index == self._session_state.current_index
                    word_result = self._session_state.register_attempt(spoken_word, in_active_episode=in_episode)
                    attempts = self._session_state.get_attempts_for_current()
                    if not word_result.correct and not await self._record_reading_outcome("incorrect", self._session_state.current_index, attempts):
                        return
                    consumed_abs_sample = max(abs_pos for _, abs_pos in current_word_data)
                    self._scorer.commit_processed(consumed_abs_sample)
                    if self._asr_replay:
                        self._asr_replay.record_decision(
                            word_index=self._session_state.current_index,
                            expected_word=expected_word,
                            decision="attempt_counted" if word_result.error_type != "None" else "attempt_seen",
                            attempts=attempts,
                            threshold=threshold,
                            match_score=score,
                            spoken_word=spoken_word,
                            spoken_abs_sample=spoken_abs_sample,
                            reason=word_result.error_type or "",
                            extra={"consumed_through_abs_sample": consumed_abs_sample},
                        )

                    if attempts >= 2 and (time.time() - self._last_intervention_time > self.MIN_INTERVENTION_INTERVAL):
                        logger.info(
                            "TUTOR INVOCATION: word_index=%s attempts=%s error_type=%s",
                            self._session_state.current_index,
                            attempts,
                            word_result.error_type or "Phonological",
                        )
                        self._last_intervention_time = time.time()

                        tutor_params = {
                            "word": expected_word,
                            "word_index": self._session_state.current_index,
                            "correct": False,
                            "attempts": attempts,
                            "transcript": spoken_word,
                            "story_context": f"Reading story: {self._story.title}",
                            "error_type": word_result.error_type or "Phonological",
                        }

                        azure_insights = None
                        if not (self._brain_mode == TutorBrainMode.REALTIME and self._settings.realtime_disable_azure):
                            azure_insights = await self._get_azure_insights(expected_word)
                            if self._audio_result_is_stale(generation, word_index):
                                return

                        if azure_insights:
                            self._phoneme_history.record_azure(expected_word, azure_insights)

                        # Episode management
                        if not self._active_episode or self._active_episode.word_index != self._session_state.current_index:
                            self._active_episode = create_phonics_episode(
                                word_index=self._session_state.current_index,
                                expected_word=expected_word,
                                azure_insights=azure_insights,
                            )
                        elif self._active_episode and azure_insights:
                            should_exit, exit_reason = should_exit_episode(
                                self._active_episode, word_correct=False, azure_current=azure_insights,
                            )
                            if should_exit and "azure" in exit_reason.lower():
                                logger.info(f"EPISODE {self._active_episode.episode_id}: exit due to {exit_reason}")
                                self._active_episode.azure_final = azure_insights
                                self._active_episode = None
                                await self._ws.send_json({
                                    "type": "tutor_action",
                                    "action": "celebrate_improvement",
                                    "payload": {
                                        "message": "You're really getting better! Keep going!",
                                        "reason": exit_reason,
                                    },
                                })

                        # Try realtime mode
                        time_on_word = time.time() - self._word_start_time
                        tutor_busy = self._tutor_task is not None and not self._tutor_task.done()
                        if self._realtime_manager and time_on_word > 6.0 and not tutor_busy:
                            started = await self._start_realtime(expected_word, azure_insights)
                            if started:
                                break

                        # Regular brain
                        if self._tutor_task and not self._tutor_task.done():
                            self._tutor_task.cancel()
                        self._tutor_task = asyncio.create_task(self._run_tutor_decision(tutor_params, azure_insights))
                else:
                    consumed_abs_sample = max(abs_pos for _, abs_pos in current_word_data)
                    self._scorer.commit_processed(consumed_abs_sample)
                    if self._asr_replay:
                        self._asr_replay.record_decision(
                            word_index=self._session_state.current_index,
                            expected_word=expected_word,
                            decision="ignored",
                            attempts=self._session_state.get_attempts_for_current(),
                            threshold=threshold,
                            match_score=score,
                            spoken_word=spoken_word,
                            spoken_abs_sample=spoken_abs_sample,
                            reason="short_asr_token",
                            extra={"consumed_through_abs_sample": consumed_abs_sample},
                        )

            break

    # ------------------------------------------------------------------
    # Response window check (extracted from _handle_audio_chunk for clarity)
    # ------------------------------------------------------------------

    async def _check_response_window(self, current_word_data: List) -> List:
        """Check if speech matches response window expectations. Returns remaining word data."""
        if not current_word_data or not self._tutor_memory.response_window:
            return current_word_data

        spoken_word = current_word_data[0][0]
        spoken_abs_sample = current_word_data[0][1]
        current_expected = self._session_state.expected_word() or ""

        # Full word match — let normal matching handle it
        if spoken_word.lower() == current_expected.lower():
            self._tutor_memory.close_response_window("word_correct_detected")
            return current_word_data

        in_window, matched, match_type = self._tutor_memory.check_response_window(
            spoken_word, self._session_state.current_index,
        )

        if not in_window:
            return current_word_data

        if not matched:
            logger.debug(
                "RESPONSE_WINDOW: No match; window remains open (not counting as attempt)"
            )
            self._scorer.commit_processed(max(abs_pos for _, abs_pos in current_word_data))
            if self._asr_replay:
                self._asr_replay.record_decision(
                    word_index=self._session_state.current_index,
                    expected_word=current_expected,
                    decision="response_window_ignored",
                    attempts=self._session_state.get_attempts_for_current(),
                    spoken_word=spoken_word,
                    spoken_abs_sample=spoken_abs_sample,
                    reason="response_window_unmatched",
                )
            return []

        logger.info(
            "RESPONSE_WINDOW: Child response matched type=%s tool=%s",
            match_type,
            self._tutor_memory.response_window.tool_name if self._tutor_memory.response_window else "N/A",
        )

        # Consume utterance
        self._scorer.commit_match(spoken_abs_sample)

        tool_name = self._tutor_memory.response_window.tool_name if self._tutor_memory.response_window else ""
        expected_word_for_window = self._tutor_memory.response_window.expected_word if self._tutor_memory.response_window else current_expected
        self._tutor_memory.close_response_window("matched")

        self._last_intervention_time = time.time()
        follow_params = {
            "word": expected_word_for_window,
            "word_index": self._session_state.current_index,
            "correct": False,
            "attempts": self._session_state.get_attempts_for_current(),
            "transcript": spoken_word,
            "story_context": f"Reading story: {self._story.title}",
            "error_type": "ResponseMatched",
        }

        if self._tutor_task and not self._tutor_task.done():
            self._tutor_task.cancel()

        if tool_name == "prompt_phonetic_sound":
            self._tutor_task = asyncio.create_task(
                self._run_tutor_forced(
                    follow_params,
                    forced_tool="model_blending_assist",
                    decision_reason="ResponseWindow: child repeated prompted sound; now blend",
                    extra_memory=(
                        f"The child successfully said '{spoken_word}' after your prompt! "
                        "Now help them blend that sound into the whole word. Be encouraging!"
                    ),
                )
            )
        elif tool_name in ("model_blending_assist", "supply_word_model", "play_word_audio_slow"):
            self._tutor_task = asyncio.create_task(
                self._run_tutor_forced(
                    follow_params,
                    forced_tool="cue_visual_attention",
                    decision_reason="ResponseWindow: child repeated word after modeling; give praise",
                    extra_memory=(
                        f"Great! The child said '{spoken_word}' after your modeling. "
                        "Give brief praise and encourage them to try reading the word in the story!"
                    ),
                )
            )
        else:
            self._tutor_task = asyncio.create_task(
                self._run_tutor_decision(follow_params, None)
            )

        # Skip further processing for this utterance
        return current_word_data[1:]

    # ------------------------------------------------------------------
    # Match success
    # ------------------------------------------------------------------

    async def _send_match_success(
        self, word_result: Any, celebrate: bool = True, success_source: str = "local_asr",
    ) -> bool:
        """Send transcription success message to frontend."""
        kind = "independent" if success_source == "local_asr" else "assisted"
        if not await self._record_reading_outcome(kind, self._session_state.current_index - 1):
            return False
        checkpoint = getattr(self, "_progress_checkpoint", None)
        complete = checkpoint.complete if checkpoint else self._session_state.complete
        response_payload = {
            "type": "transcription",
            "word": word_result.word,
            "expected": word_result.expected,
            "correct": word_result.correct,
            "similarity": word_result.similarity,
            "currentIndex": checkpoint.current_index if checkpoint else self._session_state.current_index,
            "complete": complete,
            "celebrate": celebrate,
            **self._checkpoint_payload(),
        }
        await self._ws.send_json(response_payload)

        if complete:
            await self._ws.send_json({
                "type": "tutor",
                "helperType": "celebration",
                "message": "You finished the story! High five!",
            })
        return True
