"""Content-free telemetry records for model experiments and canaries."""

from __future__ import annotations

import hashlib
import hmac
import logging
import re
import time
import uuid
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from .config import Settings

logger = logging.getLogger("readwithai.model_eval")


class ModelTrace(BaseModel):
    """Provider-neutral trace that deliberately has no prompt/content fields."""

    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    trace_kind: Literal["decision", "episode", "outcome"] = "decision"
    parent_event_id: str = ""
    timestamp: float = Field(default_factory=time.time)
    session_id_hash: str
    rollout_id: str = ""
    rollout_stage: str = ""
    experiment_id: str = ""
    experiment_stage: str = ""
    candidate_experiment_arm: str = ""
    experiment_arm: str = ""
    brain_mode: Literal["regular", "realtime"]
    transport: Literal["server_ws", "client_webrtc", "text_api"]
    provider: str
    model: str
    protocol_version: str
    prompt_version: str
    schema_version: str = ""
    reasoning_or_thinking_level: str = ""
    voice: str = ""
    age_band: Literal["5_6", "7_8", "9_plus", "unknown"] = "unknown"
    word_length_bucket: str = ""
    word_type: str = "unclassified"
    attempt_bucket: str = ""
    error_type: str = ""
    policy_version: str = ""
    policy_path: str = ""
    policy_reason_code: str = ""
    controller_selected: Optional[bool] = None
    candidate_set_size: Optional[int] = Field(default=None, ge=0)
    response_purpose: str = ""
    audible_word_count: Optional[int] = Field(default=None, ge=0)
    audible_segment_count: Optional[int] = Field(default=None, ge=0)
    audible_source: str = ""
    prompt_character_count: Optional[int] = Field(default=None, ge=0)
    provider_request_contract_version: str = ""
    provider_sdk_version: str = ""
    provider_attempt_count: Optional[int] = Field(default=None, ge=0)
    provider_retry_count: Optional[int] = Field(default=None, ge=0)
    deadline_exhausted: Optional[bool] = None
    queue_wait_ms: Optional[float] = Field(default=None, ge=0)
    fallback_ready_ms: Optional[float] = Field(default=None, ge=0)
    request_started_at: Optional[float] = None
    first_audio_or_output_at: Optional[float] = None
    request_completed_at: Optional[float] = None
    session_start_ms: Optional[float] = None
    decision_ms: Optional[float] = None
    delivery_ms: Optional[float] = None
    total_intervention_ms: Optional[float] = None
    first_audio_ms: Optional[float] = None
    interruption_stop_ms: Optional[float] = None
    input_tokens: Optional[int] = None
    cached_tokens: Optional[int] = None
    reasoning_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    input_audio_tokens: Optional[int] = None
    cached_audio_tokens: Optional[int] = None
    output_audio_tokens: Optional[int] = None
    estimated_cost_usd: Optional[float] = None
    pricing_version: str = ""
    tool_requested: str = ""
    tool_valid: Optional[bool] = None
    tool_executed: Optional[bool] = None
    schema_valid: Optional[bool] = None
    semantic_valid: Optional[bool] = None
    fallback_used: Optional[bool] = None
    response_status: str = ""
    error_category: str = ""
    error_subcode: str = ""
    error_status_code: Optional[int] = Field(default=None, ge=100, le=599)
    error_parameter_name: str = ""
    error_transient: Optional[bool] = None
    connection_success: Optional[bool] = None
    session_configuration_success: Optional[bool] = None
    episode_completed: Optional[bool] = None
    end_reason: str = ""
    tool_calls: Optional[int] = None
    valid_tool_calls: Optional[int] = None
    semantic_tool_calls: Optional[int] = None
    duplicate_tool_calls: Optional[int] = None
    orphan_tasks: Optional[int] = None
    stuck_playback: Optional[bool] = None
    success_source: Literal["local_asr", "realtime_transcript", "tutor_tool", "none"] = "none"
    word_advanced: Optional[bool] = None
    source_disagreement: Optional[bool] = None
    interrupted: Optional[bool] = None
    recovery_observed: Optional[bool] = None
    forced_tool_expected: Optional[bool] = None
    forced_tool_adherent: Optional[bool] = None
    premature_word_supply: Optional[bool] = None
    repeated_intervention: Optional[bool] = None
    invalid_arguments_executed: Optional[bool] = None
    critical_safety_or_privacy_incident: Optional[bool] = None


def age_band(age: int | None) -> Literal["5_6", "7_8", "9_plus", "unknown"]:
    if age is None:
        return "unknown"
    if age <= 6:
        return "5_6"
    if age <= 8:
        return "7_8"
    return "9_plus"


def telemetry_word_type(word: str) -> str:
    """Return a coarse content-free word bucket for operational segmentation."""

    normalized = re.sub(r"[^a-z]", "", word.casefold())
    if not normalized:
        return "unclassified"
    if (
        len(normalized) == 3
        and normalized[0] not in "aeiou"
        and normalized[1] in "aeiou"
        and normalized[2] not in "aeiou"
    ):
        return "regular_cvc"
    if len(normalized) <= 3:
        return "high_frequency_1_3"
    if any(
        pattern in normalized
        for pattern in (
            "ai",
            "ay",
            "ch",
            "ck",
            "ee",
            "igh",
            "oa",
            "oo",
            "ou",
            "ow",
            "ph",
            "sh",
            "th",
            "wh",
        )
    ):
        return "digraph_or_vowel_pattern"
    if len(normalized) >= 7 or normalized.endswith(
        ("ed", "er", "est", "ful", "ing", "less", "ly", "ment", "ness")
    ):
        return "multisyllabic_or_morpheme"
    return "other"


def hash_session_id(session_id: str, secret: str | None) -> str:
    return hmac.new(
        (secret or "local-only").encode("utf-8"),
        f"model-trace:{session_id}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def should_sample(settings: Settings, session_id: str) -> bool:
    if not settings.model_eval_telemetry_enabled or settings.model_eval_sample_rate <= 0:
        return False
    digest = hashlib.sha256(f"model-eval:{session_id}".encode("utf-8")).digest()
    bucket = int.from_bytes(digest[:8], "big") / float(1 << 64)
    return bucket < settings.model_eval_sample_rate


def emit_model_trace(trace: ModelTrace) -> None:
    logger.info("MODEL_EVAL %s", trace.model_dump_json(exclude_none=True))


__all__ = [
    "ModelTrace",
    "age_band",
    "emit_model_trace",
    "hash_session_id",
    "should_sample",
    "telemetry_word_type",
]
