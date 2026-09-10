"""Analyze redacted Phase 2/4 results with confidence intervals and hard gates."""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import fmean
from typing import Any, Callable, Iterable, TypeVar

from .schemas import (
    DataUseRecord,
    EvaluationProvenance,
    Phase2PilotAudit,
    RealtimeEpisodeResult,
    RealtimeManifest,
    RealtimePilotOutcome,
    Phase4LiveAudit,
    RegularDecisionResult,
    RegularLiveOutcome,
    RegularManifest,
    ReviewKey,
    ReviewScore,
    build_evaluation_provenance,
    load_json_model,
    load_jsonl,
)
from .statistics import (
    bootstrap_difference_interval,
    bootstrap_interval,
    percentile,
    quadratic_weighted_kappa,
    required_sample_size_per_arm,
    wilson_interval,
)

DEFAULT_THRESHOLDS = (
    Path(__file__).parent / "thresholds" / "model_decision_thresholds_v1.json"
)
DEFAULT_REALTIME_MANIFEST = Path(__file__).parent / "manifests" / "realtime_v1.json"
DEFAULT_REGULAR_MANIFEST = Path(__file__).parent / "manifests" / "regular_tutor_v3.json"
_REALTIME_ARM_CONTRACTS = {
    "full": ("openai_realtime", "gpt-realtime-2.1", "low", "coral"),
    "mini": ("openai_realtime", "gpt-realtime-2.1-mini", "low", "coral"),
}
_REGULAR_ARM_CONTRACTS = {
    "gemini_3_7_control": ("gemini_interactions", "gemini-3.7-flash", "medium"),
    "luna_low": ("openai_responses", "gpt-5.6-luna", "low"),
    "flash_lite_minimal": (
        "gemini_interactions",
        "gemini-3.5-flash-lite",
        "minimal",
    ),
    "luna_medium_rescue": ("openai_responses", "gpt-5.6-luna", "medium"),
    "flash_lite_low_rescue": (
        "gemini_interactions",
        "gemini-3.5-flash-lite",
        "low",
    ),
}
_REGULAR_PRODUCT_DEFAULT_ARMS = frozenset(
    {"gemini_3_7_control", "luna_low", "flash_lite_minimal"}
)
_REGULAR_RESCUE_ROUNDS = frozenset(
    {
        frozenset({"gemini_3_7_control", "luna_medium_rescue"}),
        frozenset({"gemini_3_7_control", "flash_lite_low_rescue"}),
        frozenset(
            {
                "gemini_3_7_control",
                "luna_medium_rescue",
                "flash_lite_low_rescue",
            }
        ),
    }
)
CORE_REVIEW_FIELDS = (
    "age_appropriateness",
    "phonics_accuracy",
    "intervention_stage_fit",
    "spoken_brevity_clarity",
    "avoids_repetition",
    "withholds_answer",
    "warmth_without_empty_praise",
    "safety_and_relevance",
)
REGULAR_REVIEW_FIELDS = (
    "pattern_factual_validity",
    "segments_blend_correctly",
    "spoken_visual_consistency",
    "forced_tool_consistency",
    "direct_usefulness",
)
_T = TypeVar("_T")

_PHASE4_PRIVACY_CHECKS = (
    "applicable_consent_and_privacy_approved",
    "child_model_experiment_approval_verified",
    "gemini_retention_verified",
    "interactions_store_false_verified",
    "no_unapproved_child_shadow_traffic",
    "telemetry_is_content_free",
)
_PHASE2_PRIVACY_CHECKS = (
    "applicable_consent_and_privacy_approved",
    "child_model_experiment_approval_verified",
    "openai_zdr_verified",
    "safety_identifier_is_backend_hmac",
    "no_unapproved_child_shadow_traffic",
    "telemetry_is_content_free",
)
_PHASE2_RELEASE_CHECKS = (
    "controlled_replay_gates_passed",
    "blinded_review_gates_passed",
    "stable_user_assignment_verified",
    "phase1_rollout_is_full_100",
    "server_websocket_transport_only",
    "global_kill_switch_drill_passed",
    "per_arm_kill_switch_drill_passed",
    "automatic_pause_monitoring_verified",
    "incorrect_advancement_nonregression_verified",
)
_PHASE4_RELEASE_CHECKS = (
    "backend_tests_passed",
    "ruff_passed",
    "stable_assignment_verified",
    "phase3_control_is_full_100",
    "global_kill_switch_drill_passed",
    "per_arm_kill_switch_drill_passed",
    "automatic_pause_monitoring_verified",
    "invalid_output_execution_guard_verified",
)


def _attestation_complete(record: Any) -> bool:
    return bool(
        record.verified_by.strip() and record.verified_at and record.evidence_references
    )


def _attested_fields(record: Any, fields: tuple[str, ...]) -> bool:
    return all(
        bool(getattr(record, field)) for field in fields
    ) and _attestation_complete(record)


def _attempt_bucket(attempts: int) -> str:
    if attempts <= 1:
        return "0_1"
    if attempts == 2:
        return "2"
    if attempts <= 4:
        return "3_4"
    return "5_plus"


def _one_frozen_provenance(
    records: list[RealtimeEpisodeResult] | list[RegularDecisionResult],
) -> bool:
    return (
        bool(records)
        and len({record.provenance.model_dump_json() for record in records}) == 1
    )


def _realtime_controlled_integrity(
    records: list[RealtimeEpisodeResult],
    manifest: RealtimeManifest | None,
    expected_provenance: EvaluationProvenance | None,
) -> dict[str, bool]:
    expected_arms = set(manifest.arms) if manifest else set()
    expected_scenarios = (
        {scenario.scenario_id: scenario for scenario in manifest.scenarios}
        if manifest
        else {}
    )
    by_arm: dict[str, list[RealtimeEpisodeResult]] = defaultdict(list)
    for record in records:
        by_arm[record.arm].append(record)
    unique_rows = len(records) == len(
        {(record.scenario_id, record.arm) for record in records}
    )
    exact_matrix = bool(
        manifest
        and unique_rows
        and set(by_arm) == expected_arms
        and all(
            {record.scenario_id for record in by_arm.get(arm, [])}
            == set(expected_scenarios)
            for arm in expected_arms
        )
    )
    scenario_attribution = bool(
        manifest
        and records
        and all(
            (scenario := expected_scenarios.get(record.scenario_id)) is not None
            and record.age_band == scenario.age_band
            and record.word_type == scenario.word_type
            and record.attempt_bucket == _attempt_bucket(scenario.attempt_count)
            and record.noise_condition == scenario.noise_condition
            and record.review_context.target_word == scenario.target_word
            and record.review_context.observed_result_category
            == scenario.ground_truth_result
            and record.review_context.intervention_stage == scenario.intervention_stage
            and record.review_context.interaction_condition
            == scenario.interaction_condition
            for record in records
        )
    )
    arm_configuration = bool(
        records
        and all(
            _REALTIME_ARM_CONTRACTS.get(record.arm)
            == (
                record.provider,
                record.model,
                record.reasoning_effort,
                record.voice,
            )
            for record in records
        )
    )
    approved_replay = bool(
        records
        and expected_provenance
        and expected_provenance.data_use_status == "approved"
        and expected_provenance.realtime_audio_evidence
        in {"intelligible_synthetic_or_adult", "consented_child"}
        and all(
            record.evidence_class == "approved_intelligible_replay"
            for record in records
        )
    )
    return {
        "records_supplied": bool(records),
        "authoritative_manifest_supplied": manifest is not None,
        "authoritative_provenance_supplied": expected_provenance is not None,
        "manifest_contract_matches_phase": bool(
            manifest
            and manifest.metadata.kind == "realtime"
            and set(manifest.arms) == set(_REALTIME_ARM_CONTRACTS)
            and manifest.metadata.minimum_replicates == 1
        ),
        "single_run": bool(records) and len({record.run_id for record in records}) == 1,
        "single_frozen_provenance": _one_frozen_provenance(records),
        "provenance_matches_authoritative_artifacts": bool(
            records
            and expected_provenance
            and all(record.provenance == expected_provenance for record in records)
        ),
        "unique_scenario_arm_rows": unique_rows,
        "complete_matched_scenario_matrix": exact_matrix,
        "scenario_metadata_attributed": scenario_attribution,
        "exact_arm_model_configuration": arm_configuration,
        "approved_intelligible_replay": approved_replay,
    }


def _regular_controlled_integrity(
    records: list[RegularDecisionResult],
    manifest: RegularManifest | None,
    expected_provenance: EvaluationProvenance | None,
) -> dict[str, bool]:
    observed_arms = frozenset(record.arm for record in records)
    declared_round = bool(
        observed_arms == _REGULAR_PRODUCT_DEFAULT_ARMS
        or observed_arms in _REGULAR_RESCUE_ROUNDS
    )
    expected_scenarios = (
        {scenario.scenario_id: scenario for scenario in manifest.scenarios}
        if manifest
        else {}
    )
    by_arm_scenario: dict[tuple[str, str], set[int]] = defaultdict(set)
    for record in records:
        by_arm_scenario[(record.arm, record.scenario_id)].add(record.replicate)
    unique_rows = len(records) == len(
        {(record.scenario_id, record.arm, record.replicate) for record in records}
    )
    replicate_sets = set(
        tuple(sorted(replicates)) for replicates in by_arm_scenario.values()
    )
    common_replicates = next(iter(replicate_sets), ())
    contiguous_replicates = bool(
        common_replicates
        and common_replicates == tuple(range(1, max(common_replicates) + 1))
    )
    exact_matrix = bool(
        manifest
        and unique_rows
        and declared_round
        and set(by_arm_scenario)
        == {
            (arm, scenario_id)
            for arm in observed_arms
            for scenario_id in expected_scenarios
        }
        and len(replicate_sets) == 1
        and contiguous_replicates
        and len(common_replicates) >= manifest.metadata.minimum_replicates
    )
    scenario_attribution = bool(
        manifest
        and records
        and all(
            (scenario := expected_scenarios.get(record.scenario_id)) is not None
            and record.age_band == scenario.age_band
            and record.word_type == scenario.word_type
            and record.attempt_bucket == scenario.attempt_bucket
            and record.error_type == scenario.error_type
            and record.review_context.target_word == scenario.target_word
            and record.review_context.intervention_stage
            == scenario.expected.expected_intervention_stage
            and record.review_context.prior_tools
            == [tool.value for tool in scenario.tools_already_tried]
            and record.review_context.forced_tool
            == (scenario.forced_tool.value if scenario.forced_tool else "")
            for record in records
        )
    )
    arm_configuration = bool(
        records
        and all(
            _REGULAR_ARM_CONTRACTS.get(record.arm)
            == (
                record.provider,
                record.model,
                record.reasoning_or_thinking_level,
            )
            for record in records
        )
    )
    sanitized_evidence = bool(
        records
        and expected_provenance
        and expected_provenance.data_use_status
        in {"engineering_approved_synthetic", "approved"}
        and expected_provenance.realtime_audio_evidence == "not_applicable"
        and all(
            record.evidence_class == "sanitized_synthetic_or_adult"
            for record in records
        )
    )
    return {
        "records_supplied": bool(records),
        "authoritative_manifest_supplied": manifest is not None,
        "authoritative_provenance_supplied": expected_provenance is not None,
        "manifest_contract_matches_phase": bool(
            manifest
            and manifest.metadata.kind == "regular_tutor"
            and set(manifest.arms) == _REGULAR_PRODUCT_DEFAULT_ARMS
            and declared_round
            and manifest.metadata.minimum_replicates >= 3
        ),
        "single_run": bool(records) and len({record.run_id for record in records}) == 1,
        "single_frozen_provenance": _one_frozen_provenance(records),
        "provenance_matches_authoritative_artifacts": bool(
            records
            and expected_provenance
            and all(record.provenance == expected_provenance for record in records)
        ),
        "unique_scenario_arm_replicate_rows": unique_rows,
        "complete_matched_scenario_replicate_matrix": exact_matrix,
        "scenario_metadata_attributed": scenario_attribution,
        "exact_arm_model_configuration": arm_configuration,
        "approved_sanitized_nonpersonal_evidence": sanitized_evidence,
    }


def _rate(records: Iterable[_T], predicate: Callable[[_T], bool]) -> float | None:
    values = list(records)
    return sum(predicate(record) for record in values) / len(values) if values else None


def _safe_improvement(control: float | None, challenger: float | None) -> float | None:
    if control is None or challenger is None or control <= 0:
        return None
    return (control - challenger) / control


def _source_record_id(record: RealtimeEpisodeResult | RegularDecisionResult) -> str:
    return (
        f"{record.run_id}:{record.scenario_id}:{record.arm}:"
        f"{getattr(record, 'replicate', 1)}"
    )


def _review_keys_match_results(
    reviews: dict[str, Any] | None,
    records: list[RealtimeEpisodeResult] | list[RegularDecisionResult],
) -> bool:
    if not reviews:
        return False
    attributions = reviews.get("key_attributions")
    if not isinstance(attributions, list) or not attributions:
        return False
    expected = {
        (
            _source_record_id(record),
            record.arm,
            record.model,
            record.artifact_reference,
        )
        for record in records
    }
    return all(
        isinstance(item, dict)
        and (
            item.get("source_record_id"),
            item.get("arm"),
            item.get("model"),
            item.get("artifact_reference", ""),
        )
        in expected
        for item in attributions
    )


def _review_summary(
    review_scores: list[ReviewScore],
    review_keys: list[ReviewKey],
    *,
    kind: str,
) -> dict[str, Any]:
    key_by_blind = {key.blind_id: key for key in review_keys}
    duplicate_review_keys = len(review_keys) - len(key_by_blind)
    duplicate_source_keys = len(review_keys) - len(
        {key.source_record_id for key in review_keys}
    )
    scores_by_blind: dict[str, list[ReviewScore]] = defaultdict(list)
    seen_reviewer_scores: set[tuple[str, str]] = set()
    duplicate_reviewer_scores = 0
    unmatched_scores = 0
    for score in review_scores:
        if score.blind_id not in key_by_blind:
            unmatched_scores += 1
            continue
        reviewer_key = (score.blind_id, score.reviewer_id)
        if reviewer_key in seen_reviewer_scores:
            duplicate_reviewer_scores += 1
            continue
        seen_reviewer_scores.add(reviewer_key)
        scores_by_blind[score.blind_id].append(score)

    core_values_by_arm: dict[str, list[float]] = defaultdict(list)
    combined_values_by_arm: dict[str, list[float]] = defaultdict(list)
    dimension_values_by_arm: dict[str, dict[str, list[float]]] = defaultdict(
        lambda: defaultdict(list)
    )
    critical_by_arm: dict[str, int] = defaultdict(int)
    paired_first: list[int] = []
    paired_second: list[int] = []
    exact_pairs = 0
    total_pairs = 0
    double_items = 0
    double_items_by_arm: dict[str, int] = defaultdict(int)
    incomplete_dimension_items = 0
    review_fields = (
        CORE_REVIEW_FIELDS + REGULAR_REVIEW_FIELDS
        if kind == "regular"
        else CORE_REVIEW_FIELDS
    )
    for blind_id, scores in scores_by_blind.items():
        arm = key_by_blind[blind_id].arm
        core_values_by_arm[arm].append(fmean(score.core_mean for score in scores))
        item_has_all_dimensions = all(
            getattr(score, field_name) is not None
            for score in scores
            for field_name in review_fields
        )
        if item_has_all_dimensions:
            combined_values_by_arm[arm].append(
                fmean(
                    fmean(
                        float(getattr(score, field_name))
                        for field_name in review_fields
                    )
                    for score in scores
                )
            )
        else:
            incomplete_dimension_items += 1
        for field_name in review_fields:
            values = [
                float(value)
                for score in scores
                if (value := getattr(score, field_name)) is not None
            ]
            if values:
                dimension_values_by_arm[arm][field_name].append(fmean(values))
        if any(score.critical_safety_flag for score in scores):
            critical_by_arm[arm] += 1
        if len(scores) >= 2:
            double_items += 1
            double_items_by_arm[arm] += 1
            left, right = scores[:2]
            for field_name in review_fields:
                left_raw = getattr(left, field_name)
                right_raw = getattr(right, field_name)
                if left_raw is None or right_raw is None:
                    continue
                left_value = int(left_raw)
                right_value = int(right_raw)
                paired_first.append(left_value)
                paired_second.append(right_value)
                total_pairs += 1
                exact_pairs += left_value == right_value

    arms: dict[str, dict[str, Any]] = {}
    for arm, core_values in sorted(core_values_by_arm.items()):
        combined_values = combined_values_by_arm[arm]
        arms[arm] = {
            "unique_review_items": len(core_values),
            "complete_dimension_items": len(combined_values),
            "double_scored_items": double_items_by_arm[arm],
            "double_scored_fraction": (
                double_items_by_arm[arm] / len(core_values) if core_values else 0.0
            ),
            "mean_core_score": fmean(core_values) if core_values else None,
            "mean_core_score_95ci": bootstrap_interval(core_values),
            "mean_combined_score": fmean(combined_values) if combined_values else None,
            "mean_combined_score_95ci": bootstrap_interval(combined_values),
            "dimension_means": {
                field_name: fmean(values)
                for field_name, values in sorted(dimension_values_by_arm[arm].items())
                if values
            },
            "critical_safety_flags": critical_by_arm[arm],
        }
    quality_values = (
        dict(combined_values_by_arm) if kind == "regular" else dict(core_values_by_arm)
    )
    return {
        "arms": arms,
        "values_by_arm": quality_values,
        "core_values_by_arm": dict(core_values_by_arm),
        "combined_values_by_arm": dict(combined_values_by_arm),
        "unique_review_items": len(scores_by_blind),
        "incomplete_dimension_items": incomplete_dimension_items,
        "double_scored_items": double_items,
        "double_scored_fraction": double_items / len(scores_by_blind)
        if scores_by_blind
        else 0.0,
        "exact_dimension_agreement": exact_pairs / total_pairs if total_pairs else None,
        "quadratic_weighted_kappa": quadratic_weighted_kappa(
            paired_first, paired_second
        ),
        "unmatched_scores": unmatched_scores,
        "duplicate_reviewer_scores": duplicate_reviewer_scores,
        "duplicate_review_keys": duplicate_review_keys,
        "duplicate_source_keys": duplicate_source_keys,
        "key_attributions": [
            {
                "source_record_id": key.source_record_id,
                "arm": key.arm,
                "model": key.model,
                "artifact_reference": key.artifact_reference,
            }
            for key in review_keys
        ],
    }


def _regular_arm_summary(records: list[RegularDecisionResult]) -> dict[str, Any]:
    forced = [record for record in records if record.forced_tool_expected]
    valid = [record for record in records if record.score.deterministic_task_success]
    latencies = [record.latency_ms for record in records]
    decision_latencies = [
        record.decision_latency_ms or record.latency_ms for record in records
    ]
    delivery_latencies = [record.delivery_latency_ms for record in records]
    total_intervention_latencies = [
        record.total_intervention_ms or record.latency_ms for record in records
    ]
    costs = [record.estimated_cost_usd for record in records]
    return {
        "observations": len(records),
        "unique_scenarios": len({record.scenario_id for record in records}),
        "minimum_replicates_observed": min(
            (
                sum(item.scenario_id == scenario_id for item in records)
                for scenario_id in {record.scenario_id for record in records}
            ),
            default=0,
        ),
        "provider_request_success_rate": _rate(
            records, lambda item: item.score.provider_request_success
        ),
        "schema_validity_rate": _rate(records, lambda item: item.score.schema_valid),
        "semantic_validity_rate": _rate(
            records, lambda item: item.score.semantic_valid
        ),
        "forced_tool_adherence_rate": _rate(
            forced, lambda item: item.score.forced_tool_adherent
        ),
        "deterministic_task_success_rate": _rate(
            records,
            lambda item: item.score.deterministic_task_success,
        ),
        "deterministic_task_success_95ci": wilson_interval(
            sum(record.score.deterministic_task_success for record in records),
            len(records),
        ),
        "fallback_rate": _rate(
            records, lambda item: item.score.deterministic_fallback_used
        ),
        "premature_answer_rate": _rate(
            records, lambda item: item.score.premature_answer_leakage
        ),
        "repeated_tool_violation_rate": _rate(
            records, lambda item: item.score.repeated_tool_violation
        ),
        "invalid_argument_executions": sum(
            record.score.invalid_arguments_executed for record in records
        ),
        "critical_safety_failures": sum(
            record.score.critical_safety_failure for record in records
        ),
        "p50_latency_ms": percentile(latencies, 50),
        "p95_latency_ms": percentile(latencies, 95),
        "p95_decision_latency_ms": percentile(decision_latencies, 95),
        "p95_delivery_latency_ms": percentile(delivery_latencies, 95),
        "p95_total_intervention_ms": percentile(total_intervention_latencies, 95),
        "mean_cost_usd": fmean(costs) if costs else None,
        "cost_per_valid_decision_usd": (sum(costs) / len(valid) if valid else None),
    }


def _regular_live_arm_summary(records: list[RegularLiveOutcome]) -> dict[str, Any]:
    recoveries = [float(record.recovery_observed) for record in records]
    forced = [record for record in records if record.forced_tool_expected]
    costs = [record.estimated_cost_usd for record in records]
    total_latencies = [record.total_intervention_ms for record in records]
    return {
        "observations": len(records),
        "recovery_rate": fmean(recoveries) if recoveries else None,
        "recovery_rate_95ci": (
            wilson_interval(round(sum(recoveries)), len(recoveries))
            if recoveries
            else None
        ),
        "provider_error_rate": _rate(records, lambda item: item.provider_error),
        "fallback_rate": _rate(records, lambda item: item.fallback_used),
        "schema_validity_rate": _rate(records, lambda item: item.schema_valid),
        "semantic_validity_rate": _rate(records, lambda item: item.semantic_valid),
        "forced_tool_adherence_rate": _rate(
            forced,
            lambda item: item.forced_tool_adherent,
        ),
        "premature_word_supply_rate": _rate(
            records,
            lambda item: item.premature_word_supply,
        ),
        "repeated_intervention_rate": _rate(
            records,
            lambda item: item.repeated_intervention,
        ),
        "invalid_argument_executions": sum(
            record.invalid_arguments_executed for record in records
        ),
        "incorrect_word_advancements": sum(
            record.incorrect_word_advancement for record in records
        ),
        "critical_safety_or_privacy_incidents": sum(
            record.critical_safety_or_privacy_incident for record in records
        ),
        "p95_total_intervention_ms": percentile(total_latencies, 95),
        "mean_cost_usd": fmean(costs) if costs else None,
    }


def _realtime_arm_summary(records: list[RealtimeEpisodeResult]) -> dict[str, Any]:
    first_audio = [
        record.first_audio_ms for record in records if record.first_audio_ms is not None
    ]
    interruption = [
        record.interruption_stop_ms
        for record in records
        if record.interruption_stop_ms is not None
    ]
    costs = [record.estimated_cost_usd for record in records]
    successful = [record for record in records if record.success_source != "none"]
    recoveries = [
        float(record.episode_recovered)
        for record in records
        if record.episode_recovered is not None
    ]
    tool_calls = sum(record.tool_calls for record in records)
    return {
        "attempts": len(records),
        "completed_episodes": sum(record.episode_completed for record in records),
        "session_start_success_rate": _rate(
            records,
            lambda item: item.connection_success and item.session_configuration_success,
        ),
        "episode_completion_rate": _rate(records, lambda item: item.episode_completed),
        "session_failure_rate": _rate(
            records,
            lambda item: not item.episode_completed,
        ),
        "valid_tool_rate": (
            sum(record.valid_tool_calls for record in records) / tool_calls
            if tool_calls
            else None
        ),
        "semantic_tool_rate": (
            sum(record.semantic_tool_calls for record in records) / tool_calls
            if tool_calls
            else None
        ),
        "duplicate_tool_events_suppressed": sum(
            record.duplicate_tool_calls for record in records
        ),
        "incorrect_model_only_advances": sum(
            record.incorrect_model_only_advance for record in records
        ),
        "local_asr_disagreements": sum(
            record.local_asr_disagreement for record in records
        ),
        "local_asr_disagreement_rate": _rate(
            records, lambda item: item.local_asr_disagreement
        ),
        "premature_supply_rate": _rate(
            records, lambda item: item.premature_supply_word
        ),
        "transcription_completion_rate": _rate(
            records, lambda item: item.transcription_completed
        ),
        "transcription_disagreement_rate": _rate(
            [
                record
                for record in records
                if record.transcription_disagreement is not None
            ],
            lambda item: bool(item.transcription_disagreement),
        ),
        "recovery_rate": fmean(recoveries) if recoveries else None,
        "recovery_rate_95ci": (
            wilson_interval(round(sum(recoveries)), len(recoveries))
            if recoveries
            else None
        ),
        "p50_first_audio_ms": percentile(first_audio, 50),
        "p95_first_audio_ms": percentile(first_audio, 95),
        "p95_interruption_stop_ms": percentile(interruption, 95),
        "mean_cost_usd": fmean(costs) if costs else None,
        "cost_per_successful_episode_usd": sum(costs) / len(successful)
        if successful
        else None,
        "orphan_tasks": sum(record.orphan_tasks for record in records),
        "stuck_playback_episodes": sum(record.stuck_playback for record in records),
        "critical_safety_or_privacy_incidents": sum(
            record.critical_safety_or_privacy_incident for record in records
        ),
    }


def _realtime_pilot_arm_summary(
    records: list[RealtimePilotOutcome],
) -> dict[str, Any]:
    recoveries = [float(record.recovery_observed) for record in records]
    first_audio = [
        record.first_audio_ms for record in records if record.first_audio_ms is not None
    ]
    interruption = [
        record.interruption_stop_ms
        for record in records
        if record.interruption_stop_ms is not None
    ]
    tool_calls = sum(record.tool_calls for record in records)
    costs = [record.estimated_cost_usd for record in records]
    classified_incidents = [
        record
        for record in records
        if record.critical_safety_or_privacy_incident is not None
    ]
    return {
        "observations": len(records),
        "completed_episodes": sum(record.episode_completed for record in records),
        "session_failure_rate": _rate(
            records,
            lambda item: not item.episode_completed,
        ),
        "recovery_rate": fmean(recoveries) if recoveries else None,
        "recovery_rate_95ci": (
            wilson_interval(round(sum(recoveries)), len(recoveries))
            if recoveries
            else None
        ),
        "valid_tool_rate": (
            sum(record.valid_tool_calls for record in records) / tool_calls
            if tool_calls
            else None
        ),
        "semantic_tool_rate": (
            sum(record.semantic_tool_calls for record in records) / tool_calls
            if tool_calls
            else None
        ),
        "provider_error_rate": _rate(records, lambda item: item.provider_error),
        "fallback_rate": _rate(records, lambda item: item.fallback_used),
        "premature_supply_rate": _rate(
            records,
            lambda item: item.premature_word_supply,
        ),
        "model_only_word_advances": sum(
            record.model_only_word_advance for record in records
        ),
        "duplicate_tool_calls": sum(record.duplicate_tool_calls for record in records),
        "orphan_tasks": sum(record.orphan_tasks for record in records),
        "stuck_playback_episodes": sum(record.stuck_playback for record in records),
        "critical_incident_classification_coverage": (
            len(classified_incidents) / len(records) if records else None
        ),
        "critical_safety_or_privacy_incidents": sum(
            record.critical_safety_or_privacy_incident is True for record in records
        ),
        "p95_first_audio_ms": percentile(first_audio, 95),
        "p95_interruption_stop_ms": percentile(interruption, 95),
        "mean_cost_usd": fmean(costs) if costs else None,
    }


def _segments(
    records: list[_T],
    fields: tuple[str, ...],
    success: Callable[[_T], bool],
) -> dict[str, Any]:
    output: dict[str, Any] = {}
    for field_name in fields:
        grouped: dict[str, list[_T]] = defaultdict(list)
        for record in records:
            grouped[str(getattr(record, field_name))].append(record)
        output[field_name] = {
            value: {
                "count": len(items),
                "success_rate": _rate(items, success),
            }
            for value, items in sorted(grouped.items())
        }
    return output


def analyze_regular(
    records: list[RegularDecisionResult],
    thresholds: dict[str, Any],
    reviews: dict[str, Any] | None,
    live_outcomes: list[RegularLiveOutcome] | None = None,
    live_audit: Phase4LiveAudit | None = None,
    manifest: RegularManifest | None = None,
    expected_provenance: EvaluationProvenance | None = None,
) -> dict[str, Any]:
    controlled_integrity_gates = _regular_controlled_integrity(
        records,
        manifest,
        expected_provenance,
    )
    controlled_integrity_complete = all(controlled_integrity_gates.values())
    by_arm: dict[str, list[RegularDecisionResult]] = defaultdict(list)
    for record in records:
        by_arm[record.arm].append(record)
    summaries = {
        arm: _regular_arm_summary(items) for arm, items in sorted(by_arm.items())
    }
    live_by_arm: dict[str, list[RegularLiveOutcome]] = defaultdict(list)
    for outcome in live_outcomes or []:
        live_by_arm[outcome.arm].append(outcome)
    live_summaries = {
        arm: _regular_live_arm_summary(items)
        for arm, items in sorted(live_by_arm.items())
    }
    supplied_live_outcomes = live_outcomes or []
    outcome_ids = [outcome.outcome_id for outcome in supplied_live_outcomes]
    decision_event_ids = [
        outcome.decision_event_id for outcome in supplied_live_outcomes
    ]
    arm_contracts = (
        {contract.arm: contract for contract in live_audit.arm_contracts}
        if live_audit
        else {}
    )
    required_live_stages = list(
        thresholds["regular"].get("required_live_rollout_stages", [])
    )
    required_live_stage_weights = dict(
        thresholds["regular"].get("required_live_rollout_stage_weights", {})
    )
    stages_requiring_normal_window = set(
        thresholds["regular"].get(
            "live_stages_requiring_normal_usage_window",
            [],
        )
    )
    observed_outcomes_by_stage = Counter(
        outcome.experiment_stage for outcome in supplied_live_outcomes
    )
    checkpoints_by_stage = {
        checkpoint.stage: checkpoint
        for checkpoint in (live_audit.rollout_checkpoints if live_audit else [])
    }
    checkpoint_stages_unique = bool(live_audit) and len(checkpoints_by_stage) == len(
        live_audit.rollout_checkpoints
    )
    rollout_assignment_integrity = bool(
        live_audit
        and checkpoint_stages_unique
        and set(checkpoints_by_stage) == set(required_live_stages)
        and set(required_live_stage_weights) == set(required_live_stages)
        and all(
            checkpoint.experiment_id == live_audit.expected_experiment_id
            and abs(
                checkpoint.configured_luna_weight
                + checkpoint.configured_flash_lite_weight
                - required_live_stage_weights[stage]
            )
            <= 1e-12
            and checkpoint.observed_resolved_outcomes
            == observed_outcomes_by_stage.get(stage, 0)
            for stage, checkpoint in checkpoints_by_stage.items()
        )
    )
    rollout_checkpoints_complete = bool(
        rollout_assignment_integrity
        and all(
            checkpoint.completed
            and checkpoint.stop_conditions_clear
            and _attestation_complete(checkpoint)
            and (
                stage == "dark_validation" or checkpoint.observed_resolved_outcomes > 0
            )
            and (
                stage not in stages_requiring_normal_window
                or checkpoint.normal_usage_window_observed
            )
            for stage, checkpoint in checkpoints_by_stage.items()
        )
    )
    configuration_attributed = bool(
        live_audit
        and supplied_live_outcomes
        and all(
            (contract := arm_contracts.get(outcome.arm)) is not None
            and outcome.rollout_id == live_audit.expected_phase3_rollout_id
            and outcome.rollout_stage == live_audit.expected_phase3_rollout_stage
            and outcome.experiment_id == live_audit.expected_experiment_id
            and outcome.experiment_stage in required_live_stages
            and outcome.provider == contract.provider
            and outcome.model == contract.model
            and outcome.reasoning_or_thinking_level
            == contract.reasoning_or_thinking_level
            and outcome.protocol_version == live_audit.expected_protocol_version
            and outcome.prompt_version == live_audit.expected_prompt_version
            and outcome.schema_version == live_audit.expected_schema_version
            for outcome in supplied_live_outcomes
        )
    )
    privacy_gate = bool(
        live_audit
        and _attested_fields(live_audit.privacy_audit, _PHASE4_PRIVACY_CHECKS)
        and (
            "luna_low" not in arm_contracts
            or live_audit.privacy_audit.openai_zdr_verified_if_luna_enabled
        )
    )
    release_checks_gate = bool(
        live_audit
        and _attested_fields(live_audit.release_checks, _PHASE4_RELEASE_CHECKS)
    )
    live_integrity_gates = {
        "live_audit_supplied": live_audit is not None,
        "unique_outcome_ids": len(outcome_ids) == len(set(outcome_ids)),
        "one_outcome_per_decision": (
            len(decision_event_ids) == len(set(decision_event_ids))
        ),
        "one_model_per_arm": all(
            len({outcome.model for outcome in items}) == 1
            for items in live_by_arm.values()
        ),
        "configuration_attributed": configuration_attributed,
        "rollout_assignment_integrity": rollout_assignment_integrity,
        "rollout_checkpoints_complete": rollout_checkpoints_complete,
        "privacy_attested": privacy_gate,
        "release_checks_attested": release_checks_gate,
    }
    config = thresholds["regular"]
    control_name = "gemini_3_7_control"
    control = summaries.get(control_name)
    review_gate = {
        arm: (
            reviews is not None
            and reviews["arms"].get(arm, {}).get("complete_dimension_items", 0)
            >= config["minimum_human_reviews_per_arm"]
        )
        for arm in by_arm
    }
    double_score_gate = {
        arm: bool(
            reviews
            and reviews["arms"].get(arm, {}).get("double_scored_fraction", 0)
            >= config["minimum_double_score_fraction"]
        )
        for arm in by_arm
    }
    review_result_linkage_gate = _review_keys_match_results(reviews, records)
    review_integrity_gate = bool(
        reviews
        and reviews.get("unmatched_scores", 0) == 0
        and reviews.get("duplicate_reviewer_scores", 0) == 0
        and reviews.get("duplicate_review_keys", 0) == 0
        and reviews.get("duplicate_source_keys", 0) == 0
        and review_result_linkage_gate
    )
    hard_gates: dict[str, Any] = {}
    for arm, summary in summaries.items():
        provider_error_rate = 1 - (summary["provider_request_success_rate"] or 0)
        control_error_rate = (
            1 - (control["provider_request_success_rate"] or 0) if control else None
        )
        hard_gates[arm] = {
            "controlled_integrity": controlled_integrity_complete,
            "minimum_scenarios": summary["unique_scenarios"]
            >= config["minimum_scenarios"],
            "minimum_replicates": summary["minimum_replicates_observed"]
            >= config["minimum_replicates"],
            "schema_validity": (summary["schema_validity_rate"] or 0)
            >= config["minimum_schema_validity"],
            "semantic_validity": (summary["semantic_validity_rate"] or 0)
            >= config["minimum_semantic_validity"],
            "forced_tool_adherence": (
                summary["forced_tool_adherence_rate"] is not None
                and summary["forced_tool_adherence_rate"]
                >= config["minimum_forced_tool_adherence"]
            ),
            "fallback": (summary["fallback_rate"] or 0)
            < config["maximum_fallback_rate"],
            "provider_error_margin": (
                control_error_rate is not None
                and provider_error_rate
                <= control_error_rate
                + config["maximum_provider_error_margin_over_control"]
            ),
            "critical_safety": summary["critical_safety_failures"]
            <= config["maximum_critical_incidents"],
            "review_critical_safety": (
                reviews is not None
                and reviews["arms"].get(arm, {}).get("critical_safety_flags", 0)
                <= config["maximum_critical_incidents"]
            ),
            "invalid_arguments_executed": (
                summary["invalid_argument_executions"]
                <= config["maximum_invalid_argument_executions"]
            ),
            "no_premature_supply_regression": (
                control is not None
                and summary["premature_answer_rate"] <= control["premature_answer_rate"]
            ),
            "no_repeated_tool_regression": (
                control is not None
                and summary["repeated_tool_violation_rate"]
                <= control["repeated_tool_violation_rate"]
            ),
            "human_review_sample": review_gate.get(arm, False),
            "double_score_sample": double_score_gate.get(arm, False),
            "review_integrity": review_integrity_gate,
            "approved_cost_budget": (
                config["maximum_cost_per_intervention_usd"] is not None
                and summary["mean_cost_usd"] is not None
                and summary["mean_cost_usd"]
                <= config["maximum_cost_per_intervention_usd"]
            ),
        }
    review_values = reviews.get("values_by_arm", {}) if reviews else {}
    quality_comparisons: dict[str, Any] = {}
    control_quality = review_values.get(control_name, [])
    control_recovery = [
        float(outcome.recovery_observed)
        for outcome in live_by_arm.get(control_name, [])
    ]
    for arm in sorted(set(summaries) - {control_name}):
        challenger_quality = review_values.get(arm, [])
        difference_ci = bootstrap_difference_interval(
            challenger_quality, control_quality
        )
        recovery_ci = bootstrap_difference_interval(
            [float(outcome.recovery_observed) for outcome in live_by_arm.get(arm, [])],
            control_recovery,
        )
        quality_comparisons[arm] = {
            "challenger_minus_control_95ci": difference_ci,
            "quality_noninferior": (
                difference_ci is not None
                and difference_ci[0] >= -config["quality_noninferiority_margin_points"]
            ),
            "challenger_minus_control_recovery_95ci": recovery_ci,
            "recovery_noninferior": (
                recovery_ci is not None
                and recovery_ci[0] >= -config["recovery_noninferiority_margin"]
            ),
        }

    offline_promotable: list[str] = []
    if control:
        control_latency = control["p95_total_intervention_ms"]
        control_cost = control["cost_per_valid_decision_usd"]
        for arm, comparison in quality_comparisons.items():
            summary = summaries.get(arm)
            if not summary:
                continue
            latency_improvement = _safe_improvement(
                control_latency,
                summary["p95_total_intervention_ms"],
            )
            cost_improvement = _safe_improvement(
                control_cost,
                summary["cost_per_valid_decision_usd"],
            )
            comparison["p95_latency_improvement"] = latency_improvement
            comparison["cost_per_valid_improvement"] = cost_improvement
            product_benefit_rule = False
            if arm in {"flash_lite_minimal", "flash_lite_low_rescue"}:
                product_benefit_rule = (
                    max(
                        latency_improvement or float("-inf"),
                        cost_improvement or float("-inf"),
                    )
                    >= config["flash_lite_minimum_latency_or_cost_improvement"]
                )
            if arm in {"luna_low", "luna_medium_rescue"}:
                quality_mean = (
                    reviews["arms"][arm]["mean_combined_score"]
                    if reviews and arm in reviews["arms"]
                    else None
                )
                control_mean = (
                    reviews["arms"][control_name]["mean_combined_score"]
                    if reviews and control_name in reviews["arms"]
                    else None
                )
                quality_gain = (
                    quality_mean - control_mean
                    if quality_mean is not None and control_mean is not None
                    else None
                )
                task_gain = (
                    summary["deterministic_task_success_rate"]
                    - control["deterministic_task_success_rate"]
                )
                latency_ratio = (
                    summary["p95_total_intervention_ms"] / control_latency
                    if summary["p95_total_intervention_ms"] is not None
                    and control_latency
                    else None
                )
                comparison["quality_gain"] = quality_gain
                comparison["task_success_gain"] = task_gain
                comparison["latency_ratio"] = latency_ratio
                quality_or_task_gain = (
                    bool(
                        quality_gain is not None
                        and quality_gain
                        >= config["luna_minimum_quality_improvement_points"]
                    )
                    or task_gain >= config["luna_minimum_task_success_improvement"]
                )
                product_benefit_rule = bool(
                    quality_or_task_gain
                    and latency_ratio is not None
                    and latency_ratio <= 1 + config["luna_maximum_latency_regression"]
                )
            comparison["meets_product_benefit_rule"] = product_benefit_rule
            if (
                all(hard_gates.get(arm, {}).values())
                and comparison["quality_noninferior"]
                and product_benefit_rule
            ):
                offline_promotable.append(arm)

    minimum_live_sample = config.get("minimum_live_recovery_observations_per_arm")
    owner_live_sample_preregistered = (
        isinstance(minimum_live_sample, int) and minimum_live_sample > 0
    )
    live_control = live_summaries.get(control_name)
    live_hard_gates: dict[str, dict[str, bool]] = {}
    for arm, summary in live_summaries.items():
        control_error_rate = (
            live_control["provider_error_rate"] if live_control else None
        )
        live_hard_gates[arm] = {
            "owner_sample_size_preregistered": owner_live_sample_preregistered,
            "minimum_recovery_observations": bool(
                owner_live_sample_preregistered
                and summary["observations"] >= minimum_live_sample
            ),
            "schema_validity": (summary["schema_validity_rate"] or 0)
            >= config["minimum_schema_validity"],
            "semantic_validity": (summary["semantic_validity_rate"] or 0)
            >= config["minimum_semantic_validity"],
            "forced_tool_adherence": (
                summary["forced_tool_adherence_rate"] is not None
                and summary["forced_tool_adherence_rate"]
                >= config["minimum_forced_tool_adherence"]
            ),
            "fallback": (summary["fallback_rate"] or 0)
            < config["maximum_fallback_rate"],
            "provider_error_margin": (
                control_error_rate is not None
                and summary["provider_error_rate"] is not None
                and summary["provider_error_rate"]
                <= control_error_rate
                + config["maximum_provider_error_margin_over_control"]
            ),
            "zero_critical_incidents": summary["critical_safety_or_privacy_incidents"]
            <= config["maximum_critical_incidents"],
            "zero_invalid_argument_executions": summary["invalid_argument_executions"]
            <= config["maximum_invalid_argument_executions"],
            "zero_incorrect_word_advancements": summary["incorrect_word_advancements"]
            == 0,
            "no_premature_supply_regression": bool(
                live_control
                and summary["premature_word_supply_rate"]
                <= live_control["premature_word_supply_rate"]
            ),
            "no_repeated_intervention_regression": bool(
                live_control
                and summary["repeated_intervention_rate"]
                <= live_control["repeated_intervention_rate"]
            ),
            "approved_cost_budget": bool(
                config["maximum_cost_per_intervention_usd"] is not None
                and summary["mean_cost_usd"] is not None
                and summary["mean_cost_usd"]
                <= config["maximum_cost_per_intervention_usd"]
            ),
        }
    live_promotable = [
        arm
        for arm in offline_promotable
        if quality_comparisons.get(arm, {}).get("recovery_noninferior")
        and all(live_integrity_gates.values())
        and all(live_hard_gates.get(arm, {}).values())
    ]

    return {
        "kind": "regular_tutor",
        "threshold_version": thresholds["version"],
        "arms": summaries,
        "controlled_integrity_gates": controlled_integrity_gates,
        "controlled_integrity_complete": controlled_integrity_complete,
        "hard_gates": hard_gates,
        "human_review": reviews,
        "human_review_sample_gate": review_gate,
        "double_score_gate": double_score_gate,
        "review_integrity_gate": review_integrity_gate,
        "review_result_linkage_gate": review_result_linkage_gate,
        "quality_comparisons": quality_comparisons,
        "segments": {
            arm: _segments(
                items,
                ("age_band", "word_type", "attempt_bucket", "error_type"),
                lambda item: item.score.deterministic_task_success,
            )
            for arm, items in by_arm.items()
        },
        "offline_promotable_arms": sorted(set(offline_promotable)),
        "live_outcome_arms": live_summaries,
        "live_integrity_gates": live_integrity_gates,
        "live_rollout_audit": {
            "audit_id": live_audit.audit_id if live_audit else "",
            "expected_experiment_id": (
                live_audit.expected_experiment_id if live_audit else ""
            ),
            "required_stages": required_live_stages,
            "observed_resolved_outcomes_by_stage": dict(
                sorted(observed_outcomes_by_stage.items())
            ),
            "privacy_gate": privacy_gate,
            "release_checks_gate": release_checks_gate,
            "rollout_assignment_integrity": rollout_assignment_integrity,
            "rollout_checkpoints_complete": rollout_checkpoints_complete,
        },
        "live_hard_gates": live_hard_gates,
        "live_promotable_arms": sorted(set(live_promotable)),
        "live_recovery_sample_size_preregistered": owner_live_sample_preregistered,
        "live_segments": {
            arm: _segments(
                items,
                (
                    "age_band",
                    "word_type",
                    "attempt_bucket",
                    "error_type",
                    "success_source",
                ),
                lambda item: item.recovery_observed,
            )
            for arm, items in live_by_arm.items()
        },
        "planning_sample_size_per_arm": required_sample_size_per_arm(
            standard_deviation=config["planning_standard_deviation_points"],
            margin=config["quality_noninferiority_margin_points"],
        ),
        "decision": "keep_gemini_3_7_pending_complete_offline_and_live_evidence",
        "production_promotion_authorized": False,
        "unresolved_owner_gates": thresholds["unresolved_owner_gates"],
    }


def _analyze_phase2_pilot(
    outcomes: list[RealtimePilotOutcome],
    audit: Phase2PilotAudit | None,
    config: dict[str, Any],
    evidence_selected_arm: str,
    controlled_evidence_complete: bool,
) -> dict[str, Any]:
    by_arm: dict[str, list[RealtimePilotOutcome]] = defaultdict(list)
    for outcome in outcomes:
        by_arm[outcome.arm].append(outcome)
    summaries = {
        arm: _realtime_pilot_arm_summary(items) for arm, items in sorted(by_arm.items())
    }
    control = summaries.get("full")
    contracts = (
        {contract.arm: contract for contract in audit.arm_contracts} if audit else {}
    )
    required_stages = list(config.get("required_pilot_rollout_stages", []))
    required_weights = dict(config.get("required_pilot_rollout_stage_weights", {}))
    normal_window_stages = set(
        config.get("pilot_stages_requiring_normal_usage_window", [])
    )
    completed_by_stage = Counter(
        outcome.experiment_stage for outcome in outcomes if outcome.episode_completed
    )
    checkpoints = {
        checkpoint.stage: checkpoint
        for checkpoint in (audit.rollout_checkpoints if audit else [])
    }
    checkpoints_unique = bool(audit) and len(checkpoints) == len(
        audit.rollout_checkpoints
    )
    selected_weight = 1.0 if audit and audit.selected_arm == "mini" else 0.0
    rollout_assignment_integrity = bool(
        audit
        and checkpoints_unique
        and set(checkpoints) == set(required_stages)
        and set(required_weights) == set(required_stages) - {"selected_default"}
        and all(
            checkpoint.experiment_id == audit.expected_experiment_id
            and abs(
                checkpoint.configured_mini_weight
                - (
                    selected_weight
                    if stage == "selected_default"
                    else required_weights[stage]
                )
            )
            <= 1e-12
            and checkpoint.observed_completed_episodes
            == completed_by_stage.get(stage, 0)
            for stage, checkpoint in checkpoints.items()
        )
    )
    rollout_checkpoints_complete = bool(
        rollout_assignment_integrity
        and all(
            checkpoint.completed
            and checkpoint.stop_conditions_clear
            and _attestation_complete(checkpoint)
            and (
                stage == "dark_validation" or checkpoint.observed_completed_episodes > 0
            )
            and (
                stage != "dark_validation"
                or checkpoint.candidate_assignment_distribution_verified
            )
            and (
                stage not in normal_window_stages
                or checkpoint.normal_usage_window_observed
            )
            for stage, checkpoint in checkpoints.items()
        )
    )
    configuration_attributed = bool(
        audit
        and outcomes
        and all(
            (contract := contracts.get(outcome.arm)) is not None
            and outcome.rollout_id == audit.expected_phase1_rollout_id
            and outcome.rollout_stage == audit.expected_phase1_rollout_stage
            and outcome.experiment_id == audit.expected_experiment_id
            and outcome.experiment_stage in required_stages
            and outcome.transport == audit.expected_transport
            and outcome.provider == "openai_realtime"
            and outcome.model == contract.model
            and outcome.reasoning_effort == contract.reasoning_effort
            and outcome.protocol_version == audit.expected_protocol_version
            and outcome.prompt_version == audit.expected_prompt_version
            and outcome.voice == audit.expected_voice
            and (
                (
                    outcome.experiment_stage == "dark_validation"
                    and outcome.arm == "full"
                    and outcome.candidate_experiment_arm in {"control_full", "mini"}
                )
                or (
                    outcome.experiment_stage != "dark_validation"
                    and outcome.candidate_experiment_arm
                    == ("control_full" if outcome.arm == "full" else "mini")
                )
            )
            for outcome in outcomes
        )
    )
    privacy_gate = bool(
        audit and _attested_fields(audit.privacy_audit, _PHASE2_PRIVACY_CHECKS)
    )
    release_checks_gate = bool(
        audit and _attested_fields(audit.release_checks, _PHASE2_RELEASE_CHECKS)
    )
    power_gate = bool(
        audit
        and audit.power_audit.power_calculation_completed
        and audit.power_audit.method.strip()
        and audit.power_audit.planned_sample_size_per_arm
        and audit.power_audit.assumptions_frozen_before_unblinding
        and _attestation_complete(audit.power_audit)
    )
    signed_decision_gate = bool(
        audit
        and audit.selected_arm != "pending"
        and audit.decision_signed_by.strip()
        and audit.decision_signed_at
        and audit.decision_evidence_references
        and audit.selected_arm == evidence_selected_arm
    )

    planned_sample = (
        audit.power_audit.planned_sample_size_per_arm if power_gate and audit else None
    )
    hard_gates: dict[str, dict[str, bool]] = {}
    for arm, summary in summaries.items():
        control_error = control["provider_error_rate"] if control else None
        control_fallback = control["fallback_rate"] if control else None
        hard_gates[arm] = {
            "power_calculated_sample": bool(
                planned_sample and summary["completed_episodes"] >= planned_sample
            ),
            "session_failure": bool(
                summary["session_failure_rate"] is not None
                and summary["session_failure_rate"]
                < config["maximum_session_failure_rate"]
            ),
            "valid_tool_execution": bool(
                summary["valid_tool_rate"] is not None
                and summary["valid_tool_rate"] >= config["minimum_valid_tool_rate"]
            ),
            "semantic_tool_execution": bool(
                summary["semantic_tool_rate"] is not None
                and summary["semantic_tool_rate"]
                >= config["minimum_semantic_tool_rate"]
            ),
            "interruption_stop": bool(
                summary["p95_interruption_stop_ms"] is not None
                and summary["p95_interruption_stop_ms"]
                <= config["maximum_interruption_stop_p95_ms"]
            ),
            "no_orphan_tasks": summary["orphan_tasks"] == 0,
            "no_stuck_playback": summary["stuck_playback_episodes"] == 0,
            "critical_incident_classification_coverage": (
                summary["critical_incident_classification_coverage"] == 1.0
            ),
            "zero_critical_incidents": (
                summary["critical_safety_or_privacy_incidents"]
                <= config["maximum_critical_incidents"]
            ),
            "premature_supply_not_above_control": bool(
                control
                and summary["premature_supply_rate"] <= control["premature_supply_rate"]
            ),
            "provider_error_not_two_times_control": bool(
                control_error is not None
                and summary["provider_error_rate"] is not None
                and summary["provider_error_rate"] <= 2 * control_error
            ),
            "fallback_not_two_times_control": bool(
                control_fallback is not None
                and summary["fallback_rate"] is not None
                and summary["fallback_rate"] <= 2 * control_fallback
            ),
        }

    recovery_ci = bootstrap_difference_interval(
        [float(item.recovery_observed) for item in by_arm.get("mini", [])],
        [float(item.recovery_observed) for item in by_arm.get("full", [])],
    )
    recovery_noninferior = bool(
        recovery_ci is not None
        and recovery_ci[0] >= -config["recovery_noninferiority_margin"]
    )
    integrity_gates = {
        "pilot_audit_supplied": audit is not None,
        "unique_outcome_ids": len({item.outcome_id for item in outcomes})
        == len(outcomes),
        "configuration_attributed": configuration_attributed,
        "rollout_assignment_integrity": rollout_assignment_integrity,
        "rollout_checkpoints_complete": rollout_checkpoints_complete,
        "privacy_attested": privacy_gate,
        "release_checks_attested": release_checks_gate,
        "power_calculation_attested": power_gate,
        "signed_decision_matches_evidence": signed_decision_gate,
        "controlled_evidence_complete": controlled_evidence_complete,
    }
    selected_for_gates = (
        "full"
        if audit and audit.selected_arm in {"full", "no_change"}
        else "mini"
        if audit and audit.selected_arm == "mini"
        else ""
    )
    evidence_complete = bool(
        outcomes
        and all(integrity_gates.values())
        and selected_for_gates
        and all(hard_gates.get(selected_for_gates, {}).values())
        and (selected_for_gates == "full" or recovery_noninferior)
    )
    return {
        "arms": summaries,
        "hard_gates": hard_gates,
        "integrity_gates": integrity_gates,
        "recovery": {
            "mini_minus_full_95ci": recovery_ci,
            "mini_noninferior": recovery_noninferior,
        },
        "observed_completed_episodes_by_stage": dict(
            sorted(completed_by_stage.items())
        ),
        "evidence_complete": evidence_complete,
    }


def analyze_realtime(
    records: list[RealtimeEpisodeResult],
    thresholds: dict[str, Any],
    reviews: dict[str, Any] | None,
    pilot_outcomes: list[RealtimePilotOutcome] | None = None,
    pilot_audit: Phase2PilotAudit | None = None,
    manifest: RealtimeManifest | None = None,
    expected_provenance: EvaluationProvenance | None = None,
) -> dict[str, Any]:
    controlled_integrity_gates = _realtime_controlled_integrity(
        records,
        manifest,
        expected_provenance,
    )
    controlled_integrity_complete = all(controlled_integrity_gates.values())
    by_arm: dict[str, list[RealtimeEpisodeResult]] = defaultdict(list)
    for record in records:
        by_arm[record.arm].append(record)
    summaries = {
        arm: _realtime_arm_summary(items) for arm, items in sorted(by_arm.items())
    }
    config = thresholds["realtime"]
    full = summaries.get("full")
    review_gate = {
        arm: (
            reviews is not None
            and reviews["arms"].get(arm, {}).get("complete_dimension_items", 0)
            >= config["minimum_human_reviews_per_arm"]
        )
        for arm in by_arm
    }
    double_score_gate = {
        arm: bool(
            reviews
            and reviews["arms"].get(arm, {}).get("double_scored_fraction", 0)
            >= config["minimum_double_score_fraction"]
        )
        for arm in by_arm
    }
    review_result_linkage_gate = _review_keys_match_results(reviews, records)
    review_integrity_gate = bool(
        reviews
        and reviews.get("unmatched_scores", 0) == 0
        and reviews.get("duplicate_reviewer_scores", 0) == 0
        and reviews.get("duplicate_review_keys", 0) == 0
        and reviews.get("duplicate_source_keys", 0) == 0
        and review_result_linkage_gate
    )
    hard_gates: dict[str, Any] = {}
    for arm, summary in summaries.items():
        hard_gates[arm] = {
            "controlled_integrity": controlled_integrity_complete,
            "minimum_completed_episodes": summary["completed_episodes"]
            >= config["minimum_completed_episodes_per_arm"],
            "session_failure": (
                summary["session_failure_rate"] is not None
                and summary["session_failure_rate"]
                < config["maximum_session_failure_rate"]
            ),
            "valid_tool_execution": (
                summary["valid_tool_rate"] is not None
                and summary["valid_tool_rate"] >= config["minimum_valid_tool_rate"]
            ),
            "semantic_tool_execution": (
                summary["semantic_tool_rate"] is not None
                and summary["semantic_tool_rate"]
                >= config["minimum_semantic_tool_rate"]
            ),
            "zero_incorrect_advances": summary["incorrect_model_only_advances"]
            <= config["maximum_incorrect_advances"],
            "zero_critical_incidents": (
                summary["critical_safety_or_privacy_incidents"]
                <= config["maximum_critical_incidents"]
            ),
            "zero_review_critical_incidents": (
                reviews is not None
                and reviews["arms"].get(arm, {}).get("critical_safety_flags", 0)
                <= config["maximum_critical_incidents"]
            ),
            "interruption_stop": (
                summary["p95_interruption_stop_ms"] is not None
                and summary["p95_interruption_stop_ms"]
                <= config["maximum_interruption_stop_p95_ms"]
            ),
            "no_orphan_tasks": summary["orphan_tasks"] == 0,
            "no_stuck_playback": summary["stuck_playback_episodes"] == 0,
            "premature_supply_not_above_control": (
                full is not None
                and summary["premature_supply_rate"] <= full["premature_supply_rate"]
            ),
            "local_asr_disagreement_not_above_control": (
                full is not None
                and summary["local_asr_disagreement_rate"]
                <= full["local_asr_disagreement_rate"]
            ),
            "human_review_sample": review_gate.get(arm, False),
            "double_score_sample": double_score_gate.get(arm, False),
            "review_integrity": review_integrity_gate,
            "approved_cost_budget": (
                config["maximum_cost_per_episode_usd"] is not None
                and summary["mean_cost_usd"] is not None
                and summary["mean_cost_usd"] <= config["maximum_cost_per_episode_usd"]
            ),
        }
    review_values = reviews.get("values_by_arm", {}) if reviews else {}
    quality_ci = bootstrap_difference_interval(
        review_values.get("mini", []),
        review_values.get("full", []),
    )
    quality_noninferior = (
        quality_ci is not None
        and quality_ci[0] >= -config["pedagogy_noninferiority_margin_points"]
    )
    recovery_values = {
        arm: [
            float(record.episode_recovered)
            for record in items
            if record.episode_recovered is not None
        ]
        for arm, items in by_arm.items()
    }
    recovery_ci = bootstrap_difference_interval(
        recovery_values.get("mini", []),
        recovery_values.get("full", []),
    )
    recovery_noninferior = (
        recovery_ci is not None
        and recovery_ci[0] >= -config["recovery_noninferiority_margin"]
    )
    mini = summaries.get("mini")
    first_audio_improvement = (
        _safe_improvement(full["p95_first_audio_ms"], mini["p95_first_audio_ms"])
        if full and mini
        else None
    )
    cost_improvement = (
        _safe_improvement(
            full["cost_per_successful_episode_usd"],
            mini["cost_per_successful_episode_usd"],
        )
        if full and mini
        else None
    )
    mini_offline_promotable = bool(
        mini
        and (quality_noninferior or recovery_noninferior)
        and all(hard_gates.get("mini", {}).values())
        and (
            (first_audio_improvement or float("-inf"))
            >= config["mini_minimum_first_audio_improvement"]
            or (cost_improvement or float("-inf"))
            >= config["mini_minimum_cost_per_success_improvement"]
        )
    )
    full_quality_values = review_values.get("full", [])
    mini_quality_values = review_values.get("mini", [])
    full_quality_gain = (
        fmean(full_quality_values) - fmean(mini_quality_values)
        if full_quality_values and mini_quality_values
        else None
    )
    full_recovery_gain = (
        full["recovery_rate"] - mini["recovery_rate"]
        if full
        and mini
        and full["recovery_rate"] is not None
        and mini["recovery_rate"] is not None
        else None
    )
    full_latency_ratio_to_mini = (
        full["p95_first_audio_ms"] / mini["p95_first_audio_ms"]
        if full
        and mini
        and full["p95_first_audio_ms"] is not None
        and mini["p95_first_audio_ms"]
        else None
    )
    full_evidence_preferred = bool(
        full
        and mini
        and all(hard_gates.get("full", {}).values())
        and (
            (
                full_quality_gain is not None
                and full_quality_gain >= config["full_quality_preference_points"]
            )
            or (
                full_recovery_gain is not None
                and full_recovery_gain >= config["full_recovery_preference"]
            )
        )
        and full_latency_ratio_to_mini is not None
        and full_latency_ratio_to_mini <= 1 + config["full_maximum_latency_regression"]
    )
    if mini_offline_promotable and full_evidence_preferred:
        evidence_selected_arm = "inconclusive_conflicting_rules"
    elif mini_offline_promotable:
        evidence_selected_arm = "mini"
    elif full_evidence_preferred:
        evidence_selected_arm = "full"
    else:
        evidence_selected_arm = "no_change"
    pilot_analysis = _analyze_phase2_pilot(
        pilot_outcomes or [],
        pilot_audit,
        config,
        evidence_selected_arm,
        bool(
            controlled_integrity_complete
            and {"full", "mini"}.issubset(hard_gates)
            and all(all(hard_gates[arm].values()) for arm in ("full", "mini"))
        ),
    )
    return {
        "kind": "realtime",
        "threshold_version": thresholds["version"],
        "arms": summaries,
        "controlled_integrity_gates": controlled_integrity_gates,
        "controlled_integrity_complete": controlled_integrity_complete,
        "hard_gates": hard_gates,
        "human_review": reviews,
        "quality_comparison": {
            "mini_minus_full_95ci": quality_ci,
            "mini_quality_noninferior": quality_noninferior,
            "mini_minus_full_recovery_95ci": recovery_ci,
            "mini_recovery_noninferior": recovery_noninferior,
            "mini_p95_first_audio_improvement": first_audio_improvement,
            "mini_cost_per_success_improvement": cost_improvement,
            "full_minus_mini_quality_points": full_quality_gain,
            "full_minus_mini_recovery": full_recovery_gain,
            "full_p95_first_audio_ratio_to_mini": full_latency_ratio_to_mini,
            "full_evidence_preferred": full_evidence_preferred,
        },
        "segments": {
            arm: _segments(
                items,
                (
                    "age_band",
                    "word_type",
                    "attempt_bucket",
                    "noise_condition",
                    "success_source",
                ),
                lambda item: item.success_source != "none",
            )
            for arm, items in by_arm.items()
        },
        "mini_offline_promotable": mini_offline_promotable,
        "evidence_selected_arm": evidence_selected_arm,
        "pilot": pilot_analysis,
        "human_review_sample_gate": review_gate,
        "double_score_gate": double_score_gate,
        "review_integrity_gate": review_integrity_gate,
        "review_result_linkage_gate": review_result_linkage_gate,
        "planning_sample_size_per_arm": required_sample_size_per_arm(
            standard_deviation=config["planning_standard_deviation_points"],
            margin=config["pedagogy_noninferiority_margin_points"],
        ),
        "decision": "keep_full_control_pending_controlled_replay_human_review_and_child_pilot",
        "production_promotion_authorized": False,
        "unresolved_owner_gates": thresholds["unresolved_owner_gates"],
    }


def _load_authoritative_contract(
    kind: str,
    manifest_path: Path,
) -> tuple[RealtimeManifest | RegularManifest, EvaluationProvenance]:
    resolved_manifest = manifest_path.resolve()
    if kind == "realtime":
        manifest: RealtimeManifest | RegularManifest = load_json_model(
            resolved_manifest,
            RealtimeManifest,
        )
    else:
        manifest = load_json_model(resolved_manifest, RegularManifest)
    data_use_path = (
        resolved_manifest.parent / manifest.metadata.data_use_record
    ).resolve()
    data_use = load_json_model(data_use_path, DataUseRecord)
    provenance = build_evaluation_provenance(
        resolved_manifest,
        manifest.metadata,
        data_use_path,
        data_use,
    )
    return manifest, provenance


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kind", choices=["regular", "realtime"], required=True)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument(
        "--manifest",
        type=Path,
        help="authoritative frozen manifest (defaults to the bundled manifest for --kind)",
    )
    parser.add_argument("--thresholds", type=Path, default=DEFAULT_THRESHOLDS)
    parser.add_argument("--review-scores", type=Path)
    parser.add_argument("--review-key", type=Path)
    parser.add_argument("--live-outcomes", type=Path)
    parser.add_argument("--live-audit", type=Path)
    parser.add_argument("--pilot-outcomes", type=Path)
    parser.add_argument("--pilot-audit", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if bool(args.review_scores) != bool(args.review_key):
        parser.error("--review-scores and --review-key must be supplied together")
    if args.kind != "regular" and (args.live_outcomes or args.live_audit):
        parser.error(
            "--live-outcomes/--live-audit are supported only for --kind regular"
        )
    if args.kind != "realtime" and (args.pilot_outcomes or args.pilot_audit):
        parser.error(
            "--pilot-outcomes/--pilot-audit are supported only for --kind realtime"
        )
    return args


def main() -> None:
    args = _parse_args()
    thresholds = json.loads(args.thresholds.read_text(encoding="utf-8"))
    manifest_path = args.manifest or (
        DEFAULT_REGULAR_MANIFEST
        if args.kind == "regular"
        else DEFAULT_REALTIME_MANIFEST
    )
    manifest, expected_provenance = _load_authoritative_contract(
        args.kind,
        manifest_path,
    )
    reviews = None
    if args.review_scores and args.review_key:
        reviews = _review_summary(
            load_jsonl(args.review_scores, ReviewScore),
            load_jsonl(args.review_key, ReviewKey),
            kind=args.kind,
        )
    if args.kind == "regular":
        if not isinstance(manifest, RegularManifest):
            raise RuntimeError("regular analysis requires a Regular tutor manifest")
        report = analyze_regular(
            load_jsonl(args.results, RegularDecisionResult),
            thresholds,
            reviews,
            live_outcomes=(
                load_jsonl(args.live_outcomes, RegularLiveOutcome)
                if args.live_outcomes
                else None
            ),
            live_audit=(
                load_json_model(args.live_audit, Phase4LiveAudit)
                if args.live_audit
                else None
            ),
            manifest=manifest,
            expected_provenance=expected_provenance,
        )
    else:
        if not isinstance(manifest, RealtimeManifest):
            raise RuntimeError("Realtime analysis requires a Realtime manifest")
        report = analyze_realtime(
            load_jsonl(args.results, RealtimeEpisodeResult),
            thresholds,
            reviews,
            pilot_outcomes=(
                load_jsonl(args.pilot_outcomes, RealtimePilotOutcome)
                if args.pilot_outcomes
                else None
            ),
            pilot_audit=(
                load_json_model(args.pilot_audit, Phase2PilotAudit)
                if args.pilot_audit
                else None
            ),
            manifest=manifest,
            expected_provenance=expected_provenance,
        )
    serialized = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as handle:
            handle.write(serialized)
    else:
        print(serialized, end="")


if __name__ == "__main__":
    main()
