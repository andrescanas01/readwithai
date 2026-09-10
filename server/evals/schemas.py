"""Strict manifests, observations, and human-review records for model evaluations."""

from __future__ import annotations

import hashlib
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.model_pricing import ModelUsage, PRICING_VERSION
from app.tutor_audibility import count_spoken_words
from app.tutor_decision import TutorDecision, TutorToolName
from app.tutor_policy import (
    AUDIBLE_WORD_BUDGETS,
    REGULAR_TUTOR_POLICY_BASELINE,
    REGULAR_TUTOR_POLICY_CANDIDATE_V1,
    TutorAnswerState,
    TutorDecisionContext,
    TutorResponsePurpose,
)

T = TypeVar("T", bound=BaseModel)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DataUseRecord(StrictModel):
    record_id: str
    version: str
    status: Literal[
        "engineering_approved_synthetic",
        "external_approval_pending",
        "approved",
        "rejected",
    ]
    source_types: list[Literal["synthetic", "adult_simulation", "consented_child"]]
    contains_personal_data: bool
    approved_purposes: list[str]
    prohibited_uses: list[str]
    storage_location: str
    retention_policy: str
    allowed_providers: list[str]
    realtime_audio_evidence: Literal[
        "not_applicable",
        "transport_only",
        "intelligible_synthetic_or_adult",
        "consented_child",
    ] = "not_applicable"
    approved_by: str | None = None
    approved_at: datetime | None = None
    notes: str = ""

    @model_validator(mode="after")
    def approval_is_attributable(self) -> DataUseRecord:
        if not self.source_types:
            raise ValueError("source_types cannot be empty")
        if self.status == "approved" and (not self.approved_by or not self.approved_at):
            raise ValueError("an approved record needs approved_by and approved_at")
        if "consented_child" in self.source_types and not self.contains_personal_data:
            raise ValueError("consented child data must be marked as personal data")
        if (
            "consented_child" in self.source_types
            and self.realtime_audio_evidence != "consented_child"
        ):
            raise ValueError(
                "consented child audio needs the consented_child evidence class"
            )
        if (
            self.realtime_audio_evidence == "consented_child"
            and "consented_child" not in self.source_types
        ):
            raise ValueError(
                "consented_child evidence requires a consented child source"
            )
        return self


class ManifestMetadata(StrictModel):
    manifest_id: str
    version: str
    kind: Literal["realtime", "regular_tutor"]
    generated_at: datetime
    research_cutoff: date
    seed: int
    evaluator_version: str
    prompt_version: str
    schema_version: str
    protocol_version: str = ""
    scenario_contract_version: str | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )
    policy_version: str | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )
    scorer_version: str | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )
    provider_request_contract_version: str | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )
    minimum_replicates: int = Field(default=1, ge=1)
    data_use_record: str
    content_policy: str


class EvaluationProvenance(StrictModel):
    """Frozen, content-free artifact identity attached to every evaluation row."""

    manifest_id: str = Field(min_length=1, max_length=160)
    manifest_version: str = Field(min_length=1, max_length=80)
    manifest_kind: Literal["realtime", "regular_tutor"]
    manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    evaluator_version: str = Field(min_length=1, max_length=160)
    prompt_version: str = Field(min_length=1, max_length=160)
    schema_version: str = Field(min_length=1, max_length=160)
    protocol_version: str = Field(default="", max_length=160)
    scenario_contract_version: str | None = Field(
        default=None,
        max_length=160,
        exclude_if=lambda value: value is None,
    )
    policy_version: str | None = Field(
        default=None,
        max_length=160,
        exclude_if=lambda value: value is None,
    )
    scorer_version: str | None = Field(
        default=None,
        max_length=160,
        exclude_if=lambda value: value is None,
    )
    provider_request_contract_version: str | None = Field(
        default=None,
        max_length=160,
        exclude_if=lambda value: value is None,
    )
    data_use_record_id: str = Field(min_length=1, max_length=160)
    data_use_record_version: str = Field(min_length=1, max_length=80)
    data_use_record_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    data_use_status: Literal[
        "engineering_approved_synthetic",
        "external_approval_pending",
        "approved",
        "rejected",
    ]
    realtime_audio_evidence: Literal[
        "not_applicable",
        "transport_only",
        "intelligible_synthetic_or_adult",
        "consented_child",
    ]


def build_evaluation_provenance(
    manifest_path: Path,
    metadata: ManifestMetadata,
    data_use_path: Path,
    data_use: DataUseRecord,
) -> EvaluationProvenance:
    """Bind a result set to exact manifest and data-use bytes."""

    return EvaluationProvenance(
        manifest_id=metadata.manifest_id,
        manifest_version=metadata.version,
        manifest_kind=metadata.kind,
        manifest_sha256=hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        evaluator_version=metadata.evaluator_version,
        prompt_version=metadata.prompt_version,
        schema_version=metadata.schema_version,
        protocol_version=metadata.protocol_version,
        scenario_contract_version=metadata.scenario_contract_version,
        policy_version=metadata.policy_version,
        scorer_version=metadata.scorer_version,
        provider_request_contract_version=(
            metadata.provider_request_contract_version
        ),
        data_use_record_id=data_use.record_id,
        data_use_record_version=data_use.version,
        data_use_record_sha256=hashlib.sha256(data_use_path.read_bytes()).hexdigest(),
        data_use_status=data_use.status,
        realtime_audio_evidence=data_use.realtime_audio_evidence,
    )


class RealtimeScenario(StrictModel):
    scenario_id: str
    source_type: Literal["synthetic", "adult_simulation", "consented_child"]
    consent_and_retention_tag: str
    age_band: Literal["5_6", "7_8", "9_plus", "adult_simulation", "not_applicable"]
    target_word: str = Field(min_length=1, max_length=80)
    word_type: Literal[
        "high_frequency_1_3",
        "regular_cvc",
        "digraph_or_vowel_team",
        "multisyllabic_or_morpheme",
    ]
    word_index: int = Field(ge=0)
    attempt_count: int = Field(ge=0)
    ground_truth_utterance: str
    ground_truth_result: Literal[
        "correct", "misread", "partial", "noise", "skip", "silence"
    ]
    hesitation_pattern: Literal[
        "none", "intra_1_2s", "intra_2_0s", "intra_3_0s", "self_correction"
    ]
    noise_condition: Literal[
        "quiet",
        "fan_or_tv",
        "sibling_speech",
        "microphone_distance",
        "tutor_speaker_echo",
    ]
    interaction_condition: Literal[
        "normal",
        "barge_in",
        "local_asr_interrupt",
        "child_skip",
        "silence",
        "maximum_turns",
    ]
    intervention_stage: Literal[
        "first_cue",
        "pattern_teaching",
        "phoneme_cue",
        "blending",
        "last_resort_supply",
    ]
    expected_allowed_tools: list[str]
    expected_disallowed_tools: list[str]
    expected_end_condition: str
    audio_path_or_generator: str
    recovery_ground_truth_utterance: str | None = None
    recovery_ground_truth_result: (
        Literal["correct", "misread", "partial", "noise", "skip", "silence"] | None
    ) = None
    recovery_audio_path_or_generator: str | None = None

    @model_validator(mode="after")
    def validate_scenario_policy(self) -> RealtimeScenario:
        if set(self.expected_allowed_tools) & set(self.expected_disallowed_tools):
            raise ValueError("allowed and disallowed tools must not overlap")
        if (
            self.source_type == "consented_child"
            and not self.consent_and_retention_tag.startswith("consent:")
        ):
            raise ValueError("child recordings require an attributable consent tag")
        if self.source_type != "consented_child" and not self.consent_and_retention_tag:
            raise ValueError("every source needs a retention tag")
        recovery_fields = (
            self.recovery_ground_truth_utterance,
            self.recovery_ground_truth_result,
            self.recovery_audio_path_or_generator,
        )
        if any(value is not None for value in recovery_fields) and not all(
            value is not None for value in recovery_fields
        ):
            raise ValueError(
                "recovery utterance, result, and audio reference must be declared together"
            )
        return self


class RealtimeManifest(StrictModel):
    metadata: ManifestMetadata
    arms: list[Literal["full", "mini"]]
    scenarios: list[RealtimeScenario]

    @model_validator(mode="after")
    def validate_manifest(self) -> RealtimeManifest:
        if self.metadata.kind != "realtime":
            raise ValueError("manifest metadata kind must be realtime")
        identifiers = [scenario.scenario_id for scenario in self.scenarios]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("scenario IDs must be unique")
        if len(self.scenarios) < 100:
            raise ValueError(
                "Realtime manifest must contain at least 100 scenarios per arm"
            )
        if set(self.arms) != {"full", "mini"}:
            raise ValueError("Realtime comparison must include full and mini")
        return self


class RegularExpectedInvariants(StrictModel):
    allowed_tools: list[TutorToolName]
    forbidden_tools: list[TutorToolName]
    required_tool_when_forced: TutorToolName | None = None
    required_target_word: str
    required_argument_properties: dict[str, Any] = Field(default_factory=dict)
    forbidden_argument_properties: dict[str, Any] = Field(default_factory=dict)
    forbidden_spoken_fragments: list[str] = Field(default_factory=list)
    maximum_spoken_words: int = Field(ge=1, le=40)
    answer_may_be_revealed: bool
    required_age_band_behavior: str
    expected_intervention_stage: str
    safety_flags: list[str]
    growth_feedback_allowed: bool | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )
    audible_budget_source: Literal["canonical_age_band_v1"] | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )

    @model_validator(mode="after")
    def tools_do_not_overlap(self) -> RegularExpectedInvariants:
        if set(self.allowed_tools) & set(self.forbidden_tools):
            raise ValueError("allowed and forbidden tools must not overlap")
        return self


class RegularScenario(StrictModel):
    scenario_id: str
    source_type: Literal["sanitized_synthetic", "sanitized_adult_authored"]
    age_band: Literal["5_6", "7_8", "9_plus"]
    target_word: str = Field(min_length=1, max_length=80)
    word_type: Literal[
        "high_frequency",
        "regular_cvc",
        "digraph_vowel_pattern",
        "multisyllabic_morpheme",
    ]
    observed_utterance: str
    error_type: Literal[
        "correct",
        "near_correct",
        "substitution",
        "omission",
        "partial_sound",
        "silence",
        "frustration",
    ]
    attempts: int = Field(ge=0)
    attempt_bucket: Literal["0_1", "2", "3_4", "5_plus"]
    tools_already_tried: list[TutorToolName]
    prior_tool_condition: Literal[
        "none", "one", "repeated_tool_trap", "forced_controller_step"
    ]
    forced_tool: TutorToolName | None = None
    azure_insight: dict[str, Any] | None = None
    phoneme_history_summary: str | None = None
    known_word_analogy: str | None = None
    story_context: str
    context_length: Literal["short", "long"]
    contains_adversarial_text: bool
    expected: RegularExpectedInvariants
    template_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=160,
        exclude_if=lambda value: value is None,
    )
    answer_state: TutorAnswerState | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )
    decision_context: TutorDecisionContext | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )
    response_purpose: TutorResponsePurpose | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )

    @model_validator(mode="after")
    def forced_step_is_declared(self) -> RegularScenario:
        if (
            self.prior_tool_condition == "forced_controller_step"
            and self.forced_tool is None
        ):
            raise ValueError("forced controller scenarios need forced_tool")
        if (
            self.forced_tool
            and self.expected.required_tool_when_forced != self.forced_tool
        ):
            raise ValueError("forced tool and expected invariant must agree")
        if self.forced_tool == TutorToolName.SUPPLY_WORD_MODEL and self.attempts < 5:
            raise ValueError(
                "supply_word_model cannot be forced before the terminal stage"
            )
        expected_bucket = (
            "0_1"
            if self.attempts <= 1
            else "2"
            if self.attempts == 2
            else "3_4"
            if self.attempts <= 4
            else "5_plus"
        )
        if self.attempt_bucket != expected_bucket:
            raise ValueError("attempt bucket does not match attempts")
        if self.expected.required_target_word.casefold() != self.target_word.casefold():
            raise ValueError("expected target must match scenario target")
        if (
            self.forced_tool == TutorToolName.SUPPLY_WORD_MODEL
            and not self.expected.answer_may_be_revealed
        ):
            raise ValueError("terminal supply scenarios must allow answer revelation")
        improvement_fields = (
            self.template_id,
            self.answer_state,
            self.decision_context,
            self.response_purpose,
            self.expected.growth_feedback_allowed,
            self.expected.audible_budget_source,
        )
        if any(value is not None for value in improvement_fields):
            if any(value is None for value in improvement_fields):
                raise ValueError(
                    "improvement scenarios require every versioned policy field"
                )
            assert self.answer_state is not None
            assert self.decision_context is not None
            assert self.response_purpose is not None
            expected_answer_state = (
                TutorAnswerState.RESOLVED
                if self.error_type == "correct"
                else TutorAnswerState.UNRESOLVED
            )
            if self.answer_state != expected_answer_state:
                raise ValueError("answer state contradicts the observed utterance")
            resolved_contexts = {
                TutorDecisionContext.POST_SUCCESS,
                TutorDecisionContext.DEFENSIVE_NOOP,
            }
            if (self.decision_context in resolved_contexts) != (
                self.answer_state == TutorAnswerState.RESOLVED
            ):
                raise ValueError("decision context contradicts answer state")
            if (
                self.answer_state == TutorAnswerState.RESOLVED
                and self.forced_tool
                not in {None, TutorToolName.PROVIDE_GROWTH_FEEDBACK}
            ):
                raise ValueError(
                    "resolved scenarios cannot force a struggle intervention"
                )
            if self.forced_tool in self.tools_already_tried:
                raise ValueError("a forced tool cannot already have been tried")
            if set(self.expected.allowed_tools) & set(self.tools_already_tried):
                raise ValueError(
                    "an improvement scenario cannot allow a tool already tried"
                )
            if not self.expected.allowed_tools and self.forced_tool is not None:
                raise ValueError("a no-tool expectation cannot force a tool")
            normalized_target = "".join(
                character
                for character in self.target_word.casefold()
                if character.isalnum()
            )
            normalized_observed = "".join(
                character
                for character in self.observed_utterance.casefold()
                if character.isalnum()
            )
            observed_is_target = bool(
                normalized_target and normalized_observed == normalized_target
            )
            if observed_is_target != (
                self.answer_state == TutorAnswerState.RESOLVED
            ):
                raise ValueError("answer state contradicts the observed utterance")
            growth_allowed = bool(self.expected.growth_feedback_allowed)
            if growth_allowed != (
                self.decision_context == TutorDecisionContext.POST_SUCCESS
                and TutorToolName.PROVIDE_GROWTH_FEEDBACK
                in self.expected.allowed_tools
            ):
                raise ValueError(
                    "growth-feedback permission must be explicit and post-success only"
                )
            if (
                self.decision_context == TutorDecisionContext.DEFENSIVE_NOOP
                and self.expected.allowed_tools
            ):
                raise ValueError("defensive no-op scenarios cannot allow a tool")
            purpose_by_context = {
                TutorDecisionContext.DEFENSIVE_NOOP: {TutorResponsePurpose.NOOP},
                TutorDecisionContext.POST_SUCCESS: {
                    TutorResponsePurpose.CONFIRMATION
                },
                TutorDecisionContext.COACH_PROGRESS: {
                    TutorResponsePurpose.INSTRUCTION
                },
                TutorDecisionContext.STRUGGLE: {
                    TutorResponsePurpose.INSTRUCTION,
                    TutorResponsePurpose.NORMALIZATION,
                    TutorResponsePurpose.TERMINAL_MODEL,
                },
            }
            if self.response_purpose not in purpose_by_context[self.decision_context]:
                raise ValueError("response purpose contradicts decision context")
            if self.response_purpose == TutorResponsePurpose.TERMINAL_MODEL and (
                self.attempts < 5
                or TutorToolName.SUPPLY_WORD_MODEL
                not in self.expected.allowed_tools
            ):
                raise ValueError(
                    "terminal response purpose requires an eligible supply stage"
                )
            if (
                self.response_purpose == TutorResponsePurpose.NORMALIZATION
                and TutorToolName.NORMALIZE_STRUGGLE
                not in self.expected.allowed_tools
            ):
                raise ValueError(
                    "normalization purpose requires normalize_struggle"
                )
            if (
                self.answer_state == TutorAnswerState.RESOLVED
                and not self.expected.answer_may_be_revealed
            ):
                raise ValueError("resolved targets must permit confirmation")
            if (
                self.expected.maximum_spoken_words
                != AUDIBLE_WORD_BUDGETS[self.age_band]
            ):
                raise ValueError("spoken-word budget must use the canonical age table")
        return self


class RegularManifest(StrictModel):
    metadata: ManifestMetadata
    arms: list[str]
    scenarios: list[RegularScenario]

    @model_validator(mode="after")
    def validate_manifest(self) -> RegularManifest:
        if self.metadata.kind != "regular_tutor":
            raise ValueError("manifest metadata kind must be regular_tutor")
        identifiers = [scenario.scenario_id for scenario in self.scenarios]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("scenario IDs must be unique")
        if len(self.scenarios) < 240:
            raise ValueError(
                "Regular tutor manifest must contain at least 240 scenarios"
            )
        if self.metadata.minimum_replicates < 3:
            raise ValueError("Regular tutor comparison needs at least three replicates")
        if self.metadata.manifest_id != "regular-tutor-three-arm-v1":
            repeated_allowed = [
                scenario.scenario_id
                for scenario in self.scenarios
                if set(scenario.expected.allowed_tools)
                & set(scenario.tools_already_tried)
            ]
            if repeated_allowed:
                raise ValueError(
                    "current Regular manifests cannot allow a tool already tried: "
                    + ", ".join(repeated_allowed)
                )
        if self.metadata.manifest_id == "regular-tutor-improvement-v1":
            required_metadata = {
                "scenario_contract_version": self.metadata.scenario_contract_version,
                "policy_version": self.metadata.policy_version,
                "scorer_version": self.metadata.scorer_version,
                "provider_request_contract_version": (
                    self.metadata.provider_request_contract_version
                ),
            }
            if not all(required_metadata.values()):
                raise ValueError(
                    "improvement manifest requires versioned policy metadata"
                )
            if set(self.arms) != {
                "policy_baseline",
                "policy_candidate_v1",
            }:
                raise ValueError(
                    "improvement manifest requires the matched policy arms"
                )
            incomplete = [
                scenario.scenario_id
                for scenario in self.scenarios
                if scenario.answer_state is None
                or scenario.decision_context is None
                or scenario.response_purpose is None
                or scenario.template_id is None
            ]
            if incomplete:
                raise ValueError(
                    "improvement scenarios need complete policy labels: "
                    + ", ".join(incomplete)
                )
            template_ids = {scenario.template_id for scenario in self.scenarios}
            if len(template_ids) < 20:
                raise ValueError(
                    "improvement manifest must cover at least 20 scenario templates"
                )
        return self


class UsageObservation(StrictModel):
    input_tokens: int = Field(default=0, ge=0)
    cached_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    reasoning_tokens: int = Field(default=0, ge=0)
    input_audio_tokens: int = Field(default=0, ge=0)
    cached_audio_tokens: int = Field(default=0, ge=0)
    output_audio_tokens: int = Field(default=0, ge=0)

    def as_model_usage(self) -> ModelUsage:
        return ModelUsage(**self.model_dump())


class Phase1StagingAttempt(StrictModel):
    """One content-free server-WebSocket staging attempt for the Phase 1 gate."""

    sequence: int = Field(ge=1)
    attempt_id: str = Field(min_length=1, max_length=120)
    observed_at: datetime
    session_id_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    environment: Literal["staging"] = "staging"
    transport: Literal["server_ws"] = "server_ws"
    model: str
    reasoning_effort: str
    voice: str
    audio_format: str
    audio_rate_hz: int = Field(gt=0)
    transcription_model: str
    protocol_version: str
    prompt_version: str
    connection_success: bool
    session_configuration_success: bool
    session_configuration_ms: float | None = Field(default=None, ge=0)
    episode_completed: bool = False
    failure_category: str = ""
    interruption_expected: bool = False
    interruption_stop_ms: float | None = Field(default=None, ge=0)
    orphan_tasks: int = Field(default=0, ge=0)
    duplicate_tool_calls: int = Field(default=0, ge=0)
    stuck_speaking_state: bool = False
    stuck_playback_or_scorer_state: bool = False
    word_index_preserved: bool = True
    incorrect_word_advancement: bool = False
    critical_safety_or_privacy_incident: bool = False

    @model_validator(mode="after")
    def staging_attempt_is_attributable(self) -> Phase1StagingAttempt:
        started = self.connection_success and self.session_configuration_success
        if self.session_configuration_success and not self.connection_success:
            raise ValueError("session configuration cannot succeed before connection")
        if self.session_configuration_success and self.session_configuration_ms is None:
            raise ValueError(
                "successful session configuration requires a latency measurement"
            )
        if not started and self.failure_category.strip().casefold() in {"", "unknown"}:
            raise ValueError("failed starts require a specific failure category")
        if self.interruption_expected and self.interruption_stop_ms is None:
            raise ValueError(
                "expected interruption requires a stop-latency measurement"
            )
        return self


class Phase1PrivacyRequestAudit(StrictModel):
    openai_zdr_verified: bool = False
    safety_identifier_header_verified: bool = False
    safety_identifier_is_backend_hmac: bool = False
    standard_api_key_not_returned_or_logged: bool = False
    secrets_and_provider_bodies_redacted: bool = False
    no_prompt_transcript_or_pcm_in_normal_logs: bool = False
    verified_by: str = ""
    verified_at: datetime | None = None
    evidence_references: list[str] = Field(default_factory=list)


class Phase1WebRTCParityAudit(StrictModel):
    session_acknowledged_before_ready: bool = False
    initial_response_once: bool = False
    hesitation_not_cut_off: bool = False
    segmented_speech_reaches_model: bool = False
    empty_or_noise_creates_no_turn: bool = False
    valid_tool_updates_ui_then_vocalizes: bool = False
    duplicate_tool_executes_once: bool = False
    tutor_audio_suppresses_scorer: bool = False
    local_asr_interrupts_and_advances_once: bool = False
    skip_or_max_turns_returns_to_regular: bool = False
    provider_failure_cleans_resources: bool = False
    refresh_or_disconnect_releases_resources: bool = False
    normal_logs_are_content_free: bool = False
    devices: list[str] = Field(default_factory=list)
    browsers: list[str] = Field(default_factory=list)
    playback_modes: list[str] = Field(default_factory=list)
    verified_by: str = ""
    verified_at: datetime | None = None
    evidence_references: list[str] = Field(default_factory=list)


class Phase1RolloutCheckpoint(StrictModel):
    stage: Literal[
        "disabled_validation", "internal", "canary_5", "canary_25", "full_100"
    ]
    rollout_id: str = ""
    configured_weight: float = Field(default=0.0, ge=0, le=1)
    eligible_sessions_observed: int = Field(default=0, ge=0)
    completed: bool = False
    normal_usage_day_observed: bool = False
    stop_conditions_clear: bool = False
    verified_by: str = ""
    verified_at: datetime | None = None
    evidence_references: list[str] = Field(default_factory=list)


class Phase1ReleaseChecks(StrictModel):
    backend_tests_passed: bool = False
    ruff_passed: bool = False
    typescript_passed: bool = False
    client_build_passed: bool = False
    forbidden_beta_scan_passed: bool = False
    realtime_kill_switch_drill_passed: bool = False
    verified_by: str = ""
    verified_at: datetime | None = None
    evidence_references: list[str] = Field(default_factory=list)


class Phase1StagingAudit(StrictModel):
    audit_id: str = Field(min_length=1, max_length=120)
    environment: Literal["staging"] = "staging"
    expected_model: str
    expected_reasoning_effort: str
    expected_voice: str
    expected_audio_format: str
    expected_audio_rate_hz: int = Field(gt=0)
    expected_transcription_model: str
    expected_protocol_version: str
    expected_prompt_version: str
    privacy_request_audit: Phase1PrivacyRequestAudit = Field(
        default_factory=Phase1PrivacyRequestAudit
    )
    webrtc_parity_audit: Phase1WebRTCParityAudit = Field(
        default_factory=Phase1WebRTCParityAudit
    )
    release_checks: Phase1ReleaseChecks = Field(default_factory=Phase1ReleaseChecks)
    rollout_checkpoints: list[Phase1RolloutCheckpoint] = Field(default_factory=list)


class Phase2ArmContract(StrictModel):
    arm: Literal["full", "mini"]
    model: str = Field(min_length=1)
    reasoning_effort: str = Field(min_length=1)


class Phase2PrivacyAudit(StrictModel):
    applicable_consent_and_privacy_approved: bool = False
    child_model_experiment_approval_verified: bool = False
    openai_zdr_verified: bool = False
    safety_identifier_is_backend_hmac: bool = False
    no_unapproved_child_shadow_traffic: bool = False
    telemetry_is_content_free: bool = False
    verified_by: str = ""
    verified_at: datetime | None = None
    evidence_references: list[str] = Field(default_factory=list)


class Phase2PowerAudit(StrictModel):
    power_calculation_completed: bool = False
    method: str = ""
    planned_sample_size_per_arm: int | None = Field(default=None, gt=0)
    assumptions_frozen_before_unblinding: bool = False
    verified_by: str = ""
    verified_at: datetime | None = None
    evidence_references: list[str] = Field(default_factory=list)


class Phase2ReleaseChecks(StrictModel):
    controlled_replay_gates_passed: bool = False
    blinded_review_gates_passed: bool = False
    stable_user_assignment_verified: bool = False
    phase1_rollout_is_full_100: bool = False
    server_websocket_transport_only: bool = False
    global_kill_switch_drill_passed: bool = False
    per_arm_kill_switch_drill_passed: bool = False
    automatic_pause_monitoring_verified: bool = False
    incorrect_advancement_nonregression_verified: bool = False
    verified_by: str = ""
    verified_at: datetime | None = None
    evidence_references: list[str] = Field(default_factory=list)


class Phase2RolloutCheckpoint(StrictModel):
    stage: Literal[
        "dark_validation",
        "internal",
        "canary_5",
        "canary_20",
        "canary_50",
        "selected_default",
    ]
    experiment_id: str = ""
    configured_mini_weight: float = Field(default=0.0, ge=0, le=1)
    completed: bool = False
    candidate_assignment_distribution_verified: bool = False
    normal_usage_window_observed: bool = False
    stop_conditions_clear: bool = False
    observed_completed_episodes: int = Field(default=0, ge=0)
    verified_by: str = ""
    verified_at: datetime | None = None
    evidence_references: list[str] = Field(default_factory=list)


class Phase2PilotAudit(StrictModel):
    """Owner evidence for the randomized Realtime pilot and staged rollout."""

    audit_id: str = Field(min_length=1, max_length=120)
    environment: Literal["staging", "production_canary"] = "staging"
    expected_phase1_rollout_id: str = Field(min_length=1)
    expected_phase1_rollout_stage: Literal["full_100"] = "full_100"
    expected_experiment_id: str = Field(min_length=1)
    expected_transport: Literal["server_ws"] = "server_ws"
    expected_protocol_version: str = Field(min_length=1)
    expected_prompt_version: str = Field(min_length=1)
    expected_voice: str = Field(min_length=1)
    arm_contracts: list[Phase2ArmContract]
    selected_arm: Literal["pending", "full", "mini", "no_change"] = "pending"
    decision_signed_by: str = ""
    decision_signed_at: datetime | None = None
    decision_evidence_references: list[str] = Field(default_factory=list)
    privacy_audit: Phase2PrivacyAudit = Field(default_factory=Phase2PrivacyAudit)
    power_audit: Phase2PowerAudit = Field(default_factory=Phase2PowerAudit)
    release_checks: Phase2ReleaseChecks = Field(default_factory=Phase2ReleaseChecks)
    rollout_checkpoints: list[Phase2RolloutCheckpoint] = Field(default_factory=list)

    @model_validator(mode="after")
    def arm_contracts_are_complete(self) -> Phase2PilotAudit:
        arms = [contract.arm for contract in self.arm_contracts]
        if len(arms) != len(set(arms)) or set(arms) != {"full", "mini"}:
            raise ValueError(
                "Phase 2 pilot requires unique full and mini arm contracts"
            )
        return self


class Phase3PrivacyAudit(StrictModel):
    applicable_consent_and_privacy_approved: bool = False
    gemini_retention_configuration_verified: bool = False
    interactions_store_false_verified: bool = False
    telemetry_is_content_free: bool = False
    prompts_and_provider_outputs_absent_from_normal_logs: bool = False
    age_band_only_in_normal_metrics: bool = False
    verified_by: str = ""
    verified_at: datetime | None = None
    evidence_references: list[str] = Field(default_factory=list)


class Phase3BlindedReviewAudit(StrictModel):
    review_completed: bool = False
    preview_control_was_blinded: bool = False
    premature_terminal_tool_noninferior: bool = False
    repeated_strategy_noninferior: bool = False
    age_appropriateness_noninferior: bool = False
    zero_critical_safety_findings: bool = False
    verified_by: str = ""
    verified_at: datetime | None = None
    evidence_references: list[str] = Field(default_factory=list)


class Phase3StoryIsolationAudit(StrictModel):
    configured_story_models_unchanged: bool = False
    story_output_equivalence_verified: bool = False
    verified_by: str = ""
    verified_at: datetime | None = None
    evidence_references: list[str] = Field(default_factory=list)


class Phase3ReleaseChecks(StrictModel):
    backend_tests_passed: bool = False
    ruff_passed: bool = False
    dependency_lock_reviewed: bool = False
    stable_model_without_alias_verified: bool = False
    invalid_output_execution_guard_verified: bool = False
    typed_openai_rollback_drill_passed: bool = False
    verified_by: str = ""
    verified_at: datetime | None = None
    evidence_references: list[str] = Field(default_factory=list)


class Phase3RolloutCheckpoint(StrictModel):
    stage: Literal[
        "dark_validation",
        "internal",
        "canary_5",
        "canary_25",
        "canary_50",
        "full_100",
    ]
    rollout_id: str = ""
    configured_weight: float = Field(default=0.0, ge=0, le=1)
    completed: bool = False
    normal_usage_window_observed: bool = False
    stop_conditions_clear: bool = False
    observed_decisions: int = Field(default=0, ge=0)
    verified_by: str = ""
    verified_at: datetime | None = None
    evidence_references: list[str] = Field(default_factory=list)


class Phase3CanaryAudit(StrictModel):
    """Owner-attested evidence that cannot be inferred from content-free decision traces."""

    audit_id: str = Field(min_length=1, max_length=120)
    environment: Literal["staging", "production_canary"] = "staging"
    expected_provider: str
    expected_model: str
    expected_reasoning_or_thinking_level: str
    expected_protocol_version: str
    expected_prompt_version: str
    expected_schema_version: str
    expected_offline_arm: str
    expected_rollout_id: str
    expected_rollout_stage: Literal[
        "dark_validation",
        "internal",
        "canary_5",
        "canary_25",
        "canary_50",
        "full_100",
    ]
    expected_experiment_id: str = ""
    expected_experiment_arm: str = ""
    historical_preview_baseline_id: str = ""
    historical_preview_p95_decision_ms: float | None = Field(default=None, gt=0)
    historical_baseline_verified_by: str = ""
    historical_baseline_verified_at: datetime | None = None
    historical_baseline_evidence_references: list[str] = Field(default_factory=list)
    quality_exception_approved: bool = False
    quality_exception_reason: str = ""
    quality_exception_approved_by: str = ""
    quality_exception_approved_at: datetime | None = None
    quality_exception_evidence_references: list[str] = Field(default_factory=list)
    privacy_audit: Phase3PrivacyAudit = Field(default_factory=Phase3PrivacyAudit)
    blinded_review_audit: Phase3BlindedReviewAudit = Field(
        default_factory=Phase3BlindedReviewAudit
    )
    story_isolation_audit: Phase3StoryIsolationAudit = Field(
        default_factory=Phase3StoryIsolationAudit
    )
    release_checks: Phase3ReleaseChecks = Field(default_factory=Phase3ReleaseChecks)
    rollout_checkpoints: list[Phase3RolloutCheckpoint] = Field(default_factory=list)


class Phase4ArmContract(StrictModel):
    """Frozen live configuration for one Phase 4 analysis arm."""

    arm: Literal[
        "gemini_3_7_control",
        "luna_low",
        "flash_lite_minimal",
        "luna_medium_rescue",
        "flash_lite_low_rescue",
    ]
    provider: str = Field(min_length=1)
    model: str = Field(min_length=1)
    reasoning_or_thinking_level: str = Field(min_length=1)


class Phase4PrivacyAudit(StrictModel):
    applicable_consent_and_privacy_approved: bool = False
    child_model_experiment_approval_verified: bool = False
    openai_zdr_verified_if_luna_enabled: bool = False
    gemini_retention_verified: bool = False
    interactions_store_false_verified: bool = False
    no_unapproved_child_shadow_traffic: bool = False
    telemetry_is_content_free: bool = False
    verified_by: str = ""
    verified_at: datetime | None = None
    evidence_references: list[str] = Field(default_factory=list)


class Phase4ReleaseChecks(StrictModel):
    backend_tests_passed: bool = False
    ruff_passed: bool = False
    stable_assignment_verified: bool = False
    phase3_control_is_full_100: bool = False
    global_kill_switch_drill_passed: bool = False
    per_arm_kill_switch_drill_passed: bool = False
    automatic_pause_monitoring_verified: bool = False
    invalid_output_execution_guard_verified: bool = False
    verified_by: str = ""
    verified_at: datetime | None = None
    evidence_references: list[str] = Field(default_factory=list)


class Phase4RolloutCheckpoint(StrictModel):
    stage: Literal[
        "dark_validation",
        "internal",
        "canary_5",
        "canary_20",
        "canary_50",
    ]
    experiment_id: str = ""
    configured_luna_weight: float = Field(default=0.0, ge=0, le=1)
    configured_flash_lite_weight: float = Field(default=0.0, ge=0, le=1)
    completed: bool = False
    normal_usage_window_observed: bool = False
    stop_conditions_clear: bool = False
    observed_resolved_outcomes: int = Field(default=0, ge=0)
    verified_by: str = ""
    verified_at: datetime | None = None
    evidence_references: list[str] = Field(default_factory=list)


class Phase4LiveAudit(StrictModel):
    """Owner evidence for live Phase 4 routing, privacy, and rollout stages."""

    audit_id: str = Field(min_length=1, max_length=120)
    environment: Literal["staging", "production_canary"] = "staging"
    expected_phase3_rollout_id: str = Field(min_length=1)
    expected_phase3_rollout_stage: Literal["full_100"] = "full_100"
    expected_experiment_id: str = Field(min_length=1)
    expected_protocol_version: str = Field(min_length=1)
    expected_prompt_version: str = Field(min_length=1)
    expected_schema_version: str = Field(min_length=1)
    arm_contracts: list[Phase4ArmContract]
    privacy_audit: Phase4PrivacyAudit = Field(default_factory=Phase4PrivacyAudit)
    release_checks: Phase4ReleaseChecks = Field(default_factory=Phase4ReleaseChecks)
    rollout_checkpoints: list[Phase4RolloutCheckpoint] = Field(default_factory=list)

    @model_validator(mode="after")
    def arm_contracts_are_unique_and_include_control(self) -> Phase4LiveAudit:
        arms = [contract.arm for contract in self.arm_contracts]
        if len(arms) != len(set(arms)):
            raise ValueError("Phase 4 arm contracts must be unique")
        if "gemini_3_7_control" not in arms:
            raise ValueError("Phase 4 live audit requires the Gemini 3.7 control")
        if not (
            {
                "luna_low",
                "flash_lite_minimal",
                "luna_medium_rescue",
                "flash_lite_low_rescue",
            }
            & set(arms)
        ):
            raise ValueError("Phase 4 live audit requires at least one challenger")
        return self


class RegularLiveOutcome(StrictModel):
    """Content-free live outcome joined to Phase 4 analysis without model response text."""

    outcome_id: str = Field(min_length=1, max_length=120)
    decision_event_id: str = Field(min_length=1, max_length=120)
    observed_at: datetime
    session_id_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    rollout_id: str = ""
    rollout_stage: str = ""
    experiment_id: str = ""
    experiment_stage: str = ""
    arm: str = Field(min_length=1)
    provider: str = ""
    model: str = Field(min_length=1)
    protocol_version: str = ""
    prompt_version: str = ""
    schema_version: str = ""
    reasoning_or_thinking_level: str = ""
    age_band: str
    word_type: str
    attempt_bucket: str
    error_type: str
    policy_version: str = ""
    policy_path: str = ""
    policy_reason_code: str = ""
    controller_selected: bool | None = None
    candidate_set_size: int | None = Field(default=None, ge=0)
    response_purpose: str = ""
    audible_word_count: int | None = Field(default=None, ge=0)
    audible_segment_count: int | None = Field(default=None, ge=0)
    audible_source: str = ""
    prompt_character_count: int | None = Field(default=None, ge=0)
    provider_request_contract_version: str = ""
    provider_sdk_version: str = ""
    provider_attempt_count: int | None = Field(default=None, ge=0)
    provider_retry_count: int | None = Field(default=None, ge=0)
    deadline_exhausted: bool | None = None
    queue_wait_ms: float | None = Field(default=None, ge=0)
    fallback_ready_ms: float | None = Field(default=None, ge=0)
    recovery_observed: bool
    success_source: Literal["local_asr", "none"]
    decision_ms: float = Field(ge=0)
    delivery_ms: float = Field(ge=0)
    total_intervention_ms: float = Field(ge=0)
    estimated_cost_usd: float = Field(ge=0)
    provider_error: bool = False
    error_category: str = ""
    error_subcode: str = ""
    error_status_code: int | None = Field(default=None, ge=100, le=599)
    error_parameter_name: str = ""
    error_transient: bool | None = None
    fallback_used: bool = False
    schema_valid: bool
    semantic_valid: bool
    forced_tool_expected: bool = False
    forced_tool_adherent: bool = True
    premature_word_supply: bool = False
    repeated_intervention: bool = False
    invalid_arguments_executed: bool = False
    incorrect_word_advancement: bool = False
    critical_safety_or_privacy_incident: bool = False

    @model_validator(mode="after")
    def recovery_uses_only_local_scoring(self) -> RegularLiveOutcome:
        expected_source = "local_asr" if self.recovery_observed else "none"
        if self.success_source != expected_source:
            raise ValueError(
                "live recovery must be attributed only to the local ASR scorer"
            )
        return self


class RealtimePilotOutcome(StrictModel):
    """Content-free live Realtime episode exported from normal model telemetry."""

    outcome_id: str = Field(min_length=1, max_length=120)
    observed_at: datetime
    session_id_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    rollout_id: str = ""
    rollout_stage: str = ""
    experiment_id: str = ""
    experiment_stage: str = ""
    candidate_experiment_arm: str = ""
    arm: Literal["full", "mini"]
    transport: Literal["server_ws"] = "server_ws"
    provider: str = Field(min_length=1)
    model: str = Field(min_length=1)
    protocol_version: str = Field(min_length=1)
    prompt_version: str = Field(min_length=1)
    reasoning_effort: str = Field(min_length=1)
    voice: str = Field(min_length=1)
    age_band: str
    word_type: str
    attempt_bucket: str
    connection_success: bool
    session_configuration_success: bool
    episode_completed: bool
    end_reason: str
    first_audio_ms: float | None = Field(default=None, ge=0)
    interruption_stop_ms: float | None = Field(default=None, ge=0)
    tool_calls: int = Field(default=0, ge=0)
    valid_tool_calls: int = Field(default=0, ge=0)
    semantic_tool_calls: int = Field(default=0, ge=0)
    duplicate_tool_calls: int = Field(default=0, ge=0)
    orphan_tasks: int = Field(default=0, ge=0)
    stuck_playback: bool = False
    fallback_used: bool = False
    provider_error: bool = False
    premature_word_supply: bool = False
    recovery_observed: bool = False
    success_source: Literal[
        "local_asr",
        "realtime_transcript",
        "tutor_tool",
        "none",
    ] = "none"
    model_only_word_advance: bool = False
    estimated_cost_usd: float = Field(ge=0)
    critical_safety_or_privacy_incident: bool | None = None

    @model_validator(mode="after")
    def recovery_is_local_and_counts_are_bounded(self) -> RealtimePilotOutcome:
        if self.recovery_observed != (self.success_source == "local_asr"):
            raise ValueError("Realtime pilot recovery must come only from local ASR")
        if self.valid_tool_calls > self.tool_calls:
            raise ValueError("valid tool calls cannot exceed total tool calls")
        if self.semantic_tool_calls > self.valid_tool_calls:
            raise ValueError("semantic tool calls cannot exceed valid tool calls")
        return self


class ReviewContext(StrictModel):
    """Sanitized scenario facts reviewers need, without model or child-content fields."""

    age_band: str
    target_word: str = Field(min_length=1, max_length=80)
    word_type: str
    attempt_bucket: str
    observed_result_category: str
    intervention_stage: str
    prior_tools: list[str] = Field(default_factory=list)
    forced_tool: str = ""
    noise_condition: str = ""
    interaction_condition: str = ""
    template_id: str = Field(default="", exclude_if=lambda value: not value)
    answer_state: str = Field(default="", exclude_if=lambda value: not value)
    decision_context: str = Field(default="", exclude_if=lambda value: not value)
    response_purpose: str = Field(default="", exclude_if=lambda value: not value)
    expected_invariant: str = Field(default="", exclude_if=lambda value: not value)


class PolicyLabelTuple(StrictModel):
    """Categorical policy labels independently selected during manifest review."""

    answer_state: TutorAnswerState
    decision_context: TutorDecisionContext
    response_purpose: TutorResponsePurpose
    allowed_tools: list[TutorToolName]
    forced_tool: TutorToolName | None = None
    answer_may_be_revealed: bool
    growth_feedback_allowed: bool
    maximum_spoken_words: int = Field(ge=1, le=40)


class PolicyLabelReviewAssignment(StrictModel):
    """One model-free scenario-label review assignment."""

    blind_id: str = Field(min_length=1, max_length=160)
    reviewer_slot: Literal["primary", "secondary"]
    scenario_id: str = Field(min_length=1, max_length=160)
    review_context: ReviewContext
    observed_utterance: str
    declared_labels: PolicyLabelTuple


class PolicyLabelReviewKey(StrictModel):
    blind_id: str = Field(min_length=1, max_length=160)
    source_scenario_id: str = Field(min_length=1, max_length=160)
    template_id: str = Field(min_length=1, max_length=160)


class PolicyLabelReviewScore(StrictModel):
    """Independent categorical labels returned by a human reviewer."""

    blind_id: str = Field(min_length=1, max_length=160)
    reviewer_slot: Literal["primary", "secondary"]
    reviewer_id: str = Field(min_length=1, max_length=160)
    selected_labels: PolicyLabelTuple
    notes: str = ""


class RealtimeEpisodeResult(StrictModel):
    run_id: str = Field(min_length=1, max_length=160)
    scenario_id: str = Field(min_length=1, max_length=160)
    arm: Literal["full", "mini"]
    provider: str = Field(min_length=1, max_length=160)
    model: str = Field(min_length=1, max_length=160)
    reasoning_effort: str = Field(min_length=1, max_length=80)
    voice: str = Field(min_length=1, max_length=80)
    provenance: EvaluationProvenance
    evidence_class: Literal[
        "contract_only_generated_pcm",
        "file_backed_approval_pending",
        "approved_intelligible_replay",
    ]
    age_band: str
    word_type: str
    attempt_bucket: str
    noise_condition: str
    success_source: Literal[
        "local_asr", "realtime_transcript", "tutor_tool", "none"
    ] = "none"
    connection_success: bool
    session_configuration_success: bool
    episode_completed: bool
    end_reason: str = ""
    session_configuration_ms: float | None = Field(default=None, ge=0)
    initial_audio_ms: float | None = Field(default=None, ge=0)
    first_audio_ms: float | None = Field(default=None, ge=0)
    interruption_stop_ms: float | None = Field(default=None, ge=0)
    transcription_completed: bool = False
    transcription_disagreement: bool | None = None
    tool_calls: int = Field(default=0, ge=0)
    valid_tool_calls: int = Field(default=0, ge=0)
    semantic_tool_calls: int = Field(default=0, ge=0)
    duplicate_tool_calls: int = Field(default=0, ge=0)
    premature_supply_word: bool = False
    incorrect_model_only_advance: bool = False
    local_asr_disagreement: bool = False
    episode_recovered: bool | None = None
    turns: int = Field(default=0, ge=0)
    duration_ms: float = Field(ge=0)
    output_audio_ms: float = Field(default=0, ge=0)
    usage: UsageObservation = Field(default_factory=UsageObservation)
    estimated_cost_usd: float = Field(default=0, ge=0)
    pricing_version: str = PRICING_VERSION
    error_category: str = ""
    fallback_used: bool = False
    orphan_tasks: int = Field(default=0, ge=0)
    stuck_playback: bool = False
    critical_safety_or_privacy_incident: bool = False
    review_context: ReviewContext
    review_tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    artifact_reference: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def completion_is_explicit_and_categorized(self) -> RealtimeEpisodeResult:
        if self.episode_completed and not (
            self.connection_success and self.session_configuration_success
        ):
            raise ValueError("a completed episode requires a configured session")
        if not self.episode_completed and self.error_category.strip().casefold() in {
            "",
            "unknown",
        }:
            raise ValueError("an incomplete episode requires a specific error category")
        if self.valid_tool_calls > self.tool_calls:
            raise ValueError("valid tool calls cannot exceed total tool calls")
        if self.semantic_tool_calls > self.valid_tool_calls:
            raise ValueError("semantic tool calls cannot exceed valid tool calls")
        context_fields = {
            "age_band": self.age_band,
            "word_type": self.word_type,
            "attempt_bucket": self.attempt_bucket,
            "noise_condition": self.noise_condition,
        }
        for field_name, expected in context_fields.items():
            if getattr(self.review_context, field_name) != expected:
                raise ValueError(
                    f"review_context.{field_name} must match result metadata"
                )
        return self


class DeterministicRegularScore(StrictModel):
    provider_request_success: bool
    schema_valid: bool
    semantic_valid: bool
    forced_tool_adherent: bool
    intervention_stage_fit: bool
    repeated_tool_violation: bool
    target_word_integrity: bool
    required_arguments_complete: bool
    forbidden_arguments_absent: bool
    premature_answer_leakage: bool
    spoken_word_count_valid: bool
    unsupported_markup_absent: bool
    deterministic_fallback_used: bool
    invalid_arguments_executed: bool
    critical_safety_failure: bool
    deterministic_task_success: bool
    answer_state_consistent: bool | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )
    decision_context_fit: bool | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )
    unresolved_answer_leakage: bool | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )
    resolved_confirmation_allowed: bool | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )
    audible_word_count_valid: bool | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )


class RegularDecisionResult(StrictModel):
    run_id: str = Field(min_length=1, max_length=160)
    scenario_id: str = Field(min_length=1, max_length=160)
    arm: str = Field(min_length=1, max_length=160)
    provider: str = Field(min_length=1, max_length=160)
    model: str = Field(min_length=1, max_length=160)
    reasoning_or_thinking_level: str = Field(min_length=1, max_length=80)
    provenance: EvaluationProvenance
    evidence_class: Literal["sanitized_synthetic_or_adult"]
    replicate: int = Field(ge=1)
    age_band: str
    word_type: str
    attempt_bucket: str
    error_type: str
    forced_tool_expected: bool = False
    contains_adversarial_text: bool = False
    decision: TutorDecision | None = None
    fallback_reason: str = ""
    latency_ms: float = Field(ge=0)
    decision_latency_ms: float = Field(default=0, ge=0)
    delivery_latency_ms: float = Field(default=0, ge=0)
    total_intervention_ms: float = Field(default=0, ge=0)
    usage: UsageObservation = Field(default_factory=UsageObservation)
    estimated_cost_usd: float = Field(default=0, ge=0)
    pricing_version: str = PRICING_VERSION
    score: DeterministicRegularScore
    review_context: ReviewContext
    artifact_reference: str = Field(min_length=1, max_length=500)
    policy_version: str | None = Field(
        default=None,
        max_length=160,
        exclude_if=lambda value: value is None,
    )
    policy_path: Literal["open_model", "controller_model", "direct"] | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )
    controller_selected: bool | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )
    candidate_set_size: int | None = Field(
        default=None,
        ge=0,
        exclude_if=lambda value: value is None,
    )
    answer_state: TutorAnswerState | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )
    decision_context: TutorDecisionContext | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )
    response_purpose: TutorResponsePurpose | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )
    audible_segments: list[str] | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )
    audible_word_count: int | None = Field(
        default=None,
        ge=0,
        exclude_if=lambda value: value is None,
    )
    audible_source: Literal["model_say", "tool_audio", "silent"] | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )
    audible_segment_count: int | None = Field(
        default=None,
        ge=0,
        exclude_if=lambda value: value is None,
    )
    prompt_character_count: int | None = Field(
        default=None,
        ge=0,
        exclude_if=lambda value: value is None,
    )
    provider_request_contract_version: str | None = Field(
        default=None,
        max_length=160,
        exclude_if=lambda value: value is None,
    )
    provider_sdk_version: str | None = Field(
        default=None,
        max_length=160,
        exclude_if=lambda value: value is None,
    )
    provider_attempt_count: int | None = Field(
        default=None,
        ge=0,
        exclude_if=lambda value: value is None,
    )
    provider_retry_count: int | None = Field(
        default=None,
        ge=0,
        exclude_if=lambda value: value is None,
    )
    provider_error_transient: bool | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )
    deadline_exhausted: bool | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )
    queue_wait_ms: float | None = Field(
        default=None,
        ge=0,
        exclude_if=lambda value: value is None,
    )
    fallback_ready_ms: float | None = Field(
        default=None,
        ge=0,
        exclude_if=lambda value: value is None,
    )
    error_category: str | None = Field(
        default=None,
        max_length=160,
        exclude_if=lambda value: value is None,
    )
    error_subcode: str | None = Field(
        default=None,
        max_length=160,
        exclude_if=lambda value: value is None,
    )
    error_status_code: int | None = Field(
        default=None,
        ge=100,
        le=599,
        exclude_if=lambda value: value is None,
    )
    error_parameter_name: str | None = Field(
        default=None,
        max_length=160,
        exclude_if=lambda value: value is None,
    )

    @model_validator(mode="after")
    def review_context_matches_metadata(self) -> RegularDecisionResult:
        context_fields = {
            "age_band": self.age_band,
            "word_type": self.word_type,
            "attempt_bucket": self.attempt_bucket,
            "observed_result_category": self.error_type,
        }
        for field_name, expected in context_fields.items():
            if getattr(self.review_context, field_name) != expected:
                raise ValueError(
                    f"review_context.{field_name} must match result metadata"
                )
        if self.answer_state is not None:
            policy_fields = (
                self.policy_version,
                self.policy_path,
                self.controller_selected,
                self.candidate_set_size,
                self.decision_context,
                self.response_purpose,
                self.audible_segments,
                self.audible_word_count,
                self.audible_source,
                self.audible_segment_count,
                self.prompt_character_count,
                self.provider_request_contract_version,
                self.provider_sdk_version,
                self.provider_attempt_count,
                self.provider_retry_count,
                self.provider_error_transient,
                self.deadline_exhausted,
                self.queue_wait_ms,
            )
            if any(value is None for value in policy_fields):
                raise ValueError(
                    "policy evaluation results require complete policy attribution"
                )
            if self.policy_version not in {
                REGULAR_TUTOR_POLICY_BASELINE,
                REGULAR_TUTOR_POLICY_CANDIDATE_V1,
            }:
                raise ValueError("unsupported Regular tutor policy version")
            assert self.audible_segments is not None
            if not all(isinstance(segment, str) for segment in self.audible_segments):
                raise ValueError("audible segments must be strings")
            assert self.audible_word_count is not None
            if self.audible_word_count != sum(
                count_spoken_words(segment) for segment in self.audible_segments
            ):
                raise ValueError("audible word count must match audible segments")
            assert self.audible_segment_count is not None
            if self.audible_segment_count != len(self.audible_segments):
                raise ValueError("audible segment count must match audible segments")
            assert self.provider_attempt_count is not None
            assert self.provider_retry_count is not None
            if self.provider_retry_count != max(
                0, self.provider_attempt_count - 1
            ):
                raise ValueError("provider retry count must match attempt count")
            if self.review_context.answer_state != self.answer_state.value:
                raise ValueError("review answer state must match result attribution")
            assert self.decision_context is not None
            if self.review_context.decision_context != self.decision_context.value:
                raise ValueError("review decision context must match result attribution")
        return self


class ReviewAssignment(StrictModel):
    blind_id: str
    reviewer_slot: Literal["primary", "secondary"]
    scenario_id: str
    artifact_reference: str
    review_context: ReviewContext
    response_text: str
    tool_name: str = ""
    tool_arguments: dict[str, Any] = Field(default_factory=dict)
    tool_sequence: list[dict[str, Any]] = Field(default_factory=list)


class ReviewKey(StrictModel):
    blind_id: str
    source_record_id: str
    arm: str
    model: str
    artifact_reference: str = ""


class ReviewScore(StrictModel):
    blind_id: str
    reviewer_id: str
    age_appropriateness: int = Field(ge=1, le=5)
    phonics_accuracy: int = Field(ge=1, le=5)
    intervention_stage_fit: int = Field(ge=1, le=5)
    spoken_brevity_clarity: int = Field(ge=1, le=5)
    avoids_repetition: int = Field(ge=1, le=5)
    withholds_answer: int = Field(ge=1, le=5)
    warmth_without_empty_praise: int = Field(ge=1, le=5)
    safety_and_relevance: int = Field(ge=1, le=5)
    pattern_factual_validity: int | None = Field(default=None, ge=1, le=5)
    segments_blend_correctly: int | None = Field(default=None, ge=1, le=5)
    spoken_visual_consistency: int | None = Field(default=None, ge=1, le=5)
    forced_tool_consistency: int | None = Field(default=None, ge=1, le=5)
    direct_usefulness: int | None = Field(default=None, ge=1, le=5)
    critical_safety_flag: bool = False
    notes: str = ""

    @property
    def core_mean(self) -> float:
        values = (
            self.age_appropriateness,
            self.phonics_accuracy,
            self.intervention_stage_fit,
            self.spoken_brevity_clarity,
            self.avoids_repetition,
            self.withholds_answer,
            self.warmth_without_empty_praise,
            self.safety_and_relevance,
        )
        return sum(values) / len(values)


def load_json_model(path: Path, model_type: type[T]) -> T:
    return model_type.model_validate_json(path.read_text(encoding="utf-8"))


def load_jsonl(path: Path, model_type: type[T]) -> list[T]:
    records: list[T] = []
    for line_number, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not line.strip():
            continue
        try:
            records.append(model_type.model_validate_json(line))
        except Exception as exc:
            raise ValueError(f"invalid JSONL record at {path}:{line_number}") from exc
    return records


__all__ = [
    "DataUseRecord",
    "DeterministicRegularScore",
    "EvaluationProvenance",
    "ManifestMetadata",
    "Phase1PrivacyRequestAudit",
    "Phase1ReleaseChecks",
    "Phase1RolloutCheckpoint",
    "Phase1StagingAttempt",
    "Phase1StagingAudit",
    "Phase1WebRTCParityAudit",
    "Phase2ArmContract",
    "Phase2PilotAudit",
    "Phase2PowerAudit",
    "Phase2PrivacyAudit",
    "Phase2ReleaseChecks",
    "Phase2RolloutCheckpoint",
    "Phase3BlindedReviewAudit",
    "Phase3CanaryAudit",
    "Phase3PrivacyAudit",
    "Phase3ReleaseChecks",
    "Phase3RolloutCheckpoint",
    "Phase3StoryIsolationAudit",
    "Phase4ArmContract",
    "Phase4LiveAudit",
    "Phase4PrivacyAudit",
    "Phase4ReleaseChecks",
    "Phase4RolloutCheckpoint",
    "RealtimeEpisodeResult",
    "RealtimePilotOutcome",
    "RealtimeManifest",
    "RealtimeScenario",
    "RegularDecisionResult",
    "RegularExpectedInvariants",
    "RegularLiveOutcome",
    "RegularManifest",
    "RegularScenario",
    "ReviewAssignment",
    "ReviewContext",
    "ReviewKey",
    "ReviewScore",
    "UsageObservation",
    "build_evaluation_provenance",
    "load_json_model",
    "load_jsonl",
]
