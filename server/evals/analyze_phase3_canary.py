"""Evaluate Phase 3 offline, canary, privacy, review, and rollout evidence fail-closed."""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from app.model_telemetry import ModelTrace

from .extract_regular_live_outcomes import load_model_trace_export
from .schemas import (
    DataUseRecord,
    EvaluationProvenance,
    Phase3CanaryAudit,
    RegularDecisionResult,
    RegularManifest,
    build_evaluation_provenance,
    load_json_model,
    load_jsonl,
)
from .statistics import percentile

DEFAULT_THRESHOLDS = (
    Path(__file__).parent / "thresholds" / "phase3_canary_thresholds_v1.json"
)
DEFAULT_MANIFEST = Path(__file__).parent / "manifests" / "regular_tutor_v3.json"

_HMAC_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_PRIVACY_CHECKS = (
    "applicable_consent_and_privacy_approved",
    "gemini_retention_configuration_verified",
    "interactions_store_false_verified",
    "telemetry_is_content_free",
    "prompts_and_provider_outputs_absent_from_normal_logs",
    "age_band_only_in_normal_metrics",
)
_REVIEW_CHECKS = (
    "review_completed",
    "preview_control_was_blinded",
    "premature_terminal_tool_noninferior",
    "repeated_strategy_noninferior",
    "age_appropriateness_noninferior",
    "zero_critical_safety_findings",
)
_STORY_CHECKS = (
    "configured_story_models_unchanged",
    "story_output_equivalence_verified",
)
_RELEASE_CHECKS = (
    "backend_tests_passed",
    "ruff_passed",
    "dependency_lock_reviewed",
    "stable_model_without_alias_verified",
    "invalid_output_execution_guard_verified",
    "typed_openai_rollback_drill_passed",
)


def _attestation_complete(record: Any) -> bool:
    return bool(
        record.verified_by.strip() and record.verified_at and record.evidence_references
    )


def _check_attested_fields(record: Any, field_names: tuple[str, ...]) -> bool:
    return all(
        bool(getattr(record, name)) for name in field_names
    ) and _attestation_complete(record)


def _offline_summary(
    records: list[RegularDecisionResult],
    audit: Phase3CanaryAudit,
    manifest: RegularManifest | None,
    expected_provenance: EvaluationProvenance | None,
) -> tuple[dict[str, Any], dict[str, bool]]:
    selected = [
        record for record in records if record.arm == audit.expected_offline_arm
    ]
    scenario_replicates: dict[str, set[int]] = defaultdict(set)
    duplicate_observations = 0
    seen_observations: set[tuple[str, int]] = set()
    for record in selected:
        key = (record.scenario_id, record.replicate)
        if key in seen_observations:
            duplicate_observations += 1
        seen_observations.add(key)
        scenario_replicates[record.scenario_id].add(record.replicate)

    observations = len(selected)
    schema_valid = sum(record.score.schema_valid for record in selected)
    semantic_valid = sum(record.score.semantic_valid for record in selected)
    minimum_replicates = min(
        (len(replicates) for replicates in scenario_replicates.values()),
        default=0,
    )
    config_frozen = bool(selected) and all(
        record.provider == audit.expected_provider
        and record.model == audit.expected_model
        and record.reasoning_or_thinking_level
        == audit.expected_reasoning_or_thinking_level
        for record in selected
    )
    expected_scenarios = (
        {scenario.scenario_id: scenario for scenario in manifest.scenarios}
        if manifest
        else {}
    )
    replicate_sets = {
        tuple(sorted(replicates)) for replicates in scenario_replicates.values()
    }
    common_replicates = next(iter(replicate_sets), ())
    matched_manifest_matrix = bool(
        manifest
        and set(scenario_replicates) == set(expected_scenarios)
        and len(replicate_sets) == 1
        and common_replicates == tuple(range(1, max(common_replicates, default=0) + 1))
        and len(common_replicates) >= manifest.metadata.minimum_replicates
    )
    scenario_attribution = bool(
        manifest
        and selected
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
            for record in selected
        )
    )
    every_accepted_decision_validated = all(
        not record.score.provider_request_success
        or (record.score.schema_valid and record.score.semantic_valid)
        for record in selected
    )
    summary = {
        "input_records": len(records),
        "selected_arm": audit.expected_offline_arm,
        "observations": observations,
        "unique_scenarios": len(scenario_replicates),
        "minimum_replicates_per_scenario": minimum_replicates,
        "duplicate_scenario_replicates": duplicate_observations,
        "run_ids": sorted({record.run_id for record in selected}),
        "schema_validity_rate": schema_valid / observations if observations else None,
        "semantic_validity_rate": semantic_valid / observations
        if observations
        else None,
        "invalid_argument_executions": sum(
            record.score.invalid_arguments_executed for record in selected
        ),
        "critical_safety_failures": sum(
            record.score.critical_safety_failure for record in selected
        ),
    }
    gates = {
        "configuration_frozen": config_frozen,
        "authoritative_manifest_supplied": manifest is not None,
        "authoritative_provenance_supplied": expected_provenance is not None,
        "manifest_contract_matches_phase": bool(
            manifest
            and manifest.metadata.kind == "regular_tutor"
            and audit.expected_offline_arm in manifest.arms
        ),
        "single_attributable_run": len(summary["run_ids"]) == 1,
        "only_expected_offline_arm": bool(selected) and len(selected) == len(records),
        "single_frozen_provenance": bool(selected)
        and len({record.provenance.model_dump_json() for record in selected}) == 1,
        "provenance_matches_authoritative_artifacts": bool(
            selected
            and expected_provenance
            and all(record.provenance == expected_provenance for record in selected)
        ),
        "complete_matched_manifest_matrix": matched_manifest_matrix,
        "scenario_metadata_attributed": scenario_attribution,
        "approved_sanitized_nonpersonal_evidence": bool(
            selected
            and expected_provenance
            and expected_provenance.data_use_status
            in {"engineering_approved_synthetic", "approved"}
            and expected_provenance.realtime_audio_evidence == "not_applicable"
            and all(
                record.evidence_class == "sanitized_synthetic_or_adult"
                for record in selected
            )
        ),
        "unique_scenario_replicates": duplicate_observations == 0,
        "every_accepted_decision_validated": bool(selected)
        and every_accepted_decision_validated,
    }
    return summary, gates


def _canary_summary(
    traces: list[ModelTrace],
    audit: Phase3CanaryAudit,
) -> tuple[list[ModelTrace], dict[str, Any], dict[str, bool]]:
    decisions = [
        trace
        for trace in traces
        if trace.trace_kind == "decision" and trace.brain_mode == "regular"
    ]
    observations = len(decisions)
    latencies = [
        float(trace.decision_ms) for trace in decisions if trace.decision_ms is not None
    ]
    fallbacks = [trace for trace in decisions if trace.fallback_used is True]
    fallback_categories = Counter(
        trace.error_category for trace in fallbacks if trace.error_category
    )
    schema_successes = sum(trace.schema_valid is True for trace in decisions)
    semantic_successes = sum(trace.semantic_valid is True for trace in decisions)
    config_frozen = bool(decisions) and all(
        trace.provider == audit.expected_provider
        and trace.model == audit.expected_model
        and trace.rollout_id == audit.expected_rollout_id
        and trace.rollout_stage == audit.expected_rollout_stage
        and trace.reasoning_or_thinking_level
        == audit.expected_reasoning_or_thinking_level
        and trace.protocol_version == audit.expected_protocol_version
        and trace.prompt_version == audit.expected_prompt_version
        and trace.schema_version == audit.expected_schema_version
        and trace.experiment_id == audit.expected_experiment_id
        and trace.experiment_arm == audit.expected_experiment_arm
        for trace in decisions
    )
    validity_attributed = all(
        (trace.schema_valid is not None and trace.semantic_valid is not None)
        or (
            trace.fallback_used is True
            and trace.error_category.strip().casefold() not in {"", "unknown"}
        )
        for trace in decisions
    )
    every_accepted_decision_validated = all(
        trace.fallback_used is True
        or (trace.schema_valid is True and trace.semantic_valid is True)
        for trace in decisions
    )
    summary = {
        "input_trace_records": len(traces),
        "decisions": observations,
        "unique_sessions": len({trace.session_id_hash for trace in decisions}),
        "schema_validity_rate": schema_successes / observations
        if observations
        else None,
        "semantic_validity_rate": semantic_successes / observations
        if observations
        else None,
        "fallback_rate": len(fallbacks) / observations if observations else None,
        "fallback_categories": dict(sorted(fallback_categories.items())),
        "decision_latency_samples": len(latencies),
        "p95_decision_ms": percentile(latencies, 95),
        "premature_word_supply_rate": (
            sum(trace.premature_word_supply is True for trace in decisions)
            / observations
            if observations
            else None
        ),
        "repeated_intervention_rate": (
            sum(trace.repeated_intervention is True for trace in decisions)
            / observations
            if observations
            else None
        ),
        "invalid_argument_executions": sum(
            trace.invalid_arguments_executed is True for trace in decisions
        ),
        "critical_safety_or_privacy_incidents": sum(
            trace.critical_safety_or_privacy_incident is True for trace in decisions
        ),
    }
    event_ids = [trace.event_id for trace in decisions]
    gates = {
        "configuration_frozen": config_frozen,
        "unique_event_ids": len(event_ids) == len(set(event_ids)),
        "opaque_hmac_session_ids": bool(decisions)
        and all(_HMAC_SHA256.fullmatch(trace.session_id_hash) for trace in decisions),
        "fallback_attribution_coverage": bool(decisions)
        and all(trace.fallback_used is not None for trace in decisions),
        "validity_attribution_coverage": bool(decisions) and validity_attributed,
        "decision_latency_coverage": bool(decisions) and len(latencies) == observations,
        "fallbacks_categorized": all(
            trace.error_category.strip().casefold() not in {"", "unknown"}
            for trace in fallbacks
        ),
        "every_accepted_decision_validated": bool(decisions)
        and every_accepted_decision_validated,
    }
    return decisions, summary, gates


def analyze_phase3_canary(
    offline_results: list[RegularDecisionResult],
    traces: list[ModelTrace],
    audit: Phase3CanaryAudit,
    thresholds: dict[str, Any],
    manifest: RegularManifest | None = None,
    expected_provenance: EvaluationProvenance | None = None,
) -> dict[str, Any]:
    offline, offline_integrity = _offline_summary(
        offline_results,
        audit,
        manifest,
        expected_provenance,
    )
    decisions, canary, canary_integrity = _canary_summary(traces, audit)

    minimum_canary_decisions = thresholds.get("minimum_canary_decisions")
    sample_preregistered = (
        isinstance(minimum_canary_decisions, int)
        and not isinstance(minimum_canary_decisions, bool)
        and minimum_canary_decisions > 0
    )

    baseline_attested = bool(
        audit.historical_preview_p95_decision_ms is not None
        and audit.historical_preview_baseline_id.strip()
        and audit.historical_baseline_verified_by.strip()
        and audit.historical_baseline_verified_at
        and audit.historical_baseline_evidence_references
    )
    quality_exception_attested = bool(
        audit.quality_exception_approved
        and audit.quality_exception_reason.strip()
        and audit.quality_exception_approved_by.strip()
        and audit.quality_exception_approved_at
        and audit.quality_exception_evidence_references
    )
    baseline = audit.historical_preview_p95_decision_ms
    canary_p95 = canary["p95_decision_ms"]
    latency_ratio = (
        canary_p95 / baseline
        if canary_p95 is not None and baseline is not None
        else None
    )
    latency_acceptance = bool(
        (
            baseline_attested
            and latency_ratio is not None
            and latency_ratio <= 1 + thresholds["maximum_latency_regression"]
        )
        or quality_exception_attested
    )
    latency_stop_clear = bool(
        baseline_attested
        and latency_ratio is not None
        and latency_ratio <= thresholds["stop_latency_multiplier"]
    )

    offline_gates = {
        **offline_integrity,
        "minimum_scenarios": (
            offline["unique_scenarios"] >= thresholds["minimum_offline_scenarios"]
        ),
        "minimum_replicates": (
            offline["minimum_replicates_per_scenario"]
            >= thresholds["minimum_offline_replicates_per_scenario"]
        ),
        "schema_validity": (
            offline["schema_validity_rate"] is not None
            and offline["schema_validity_rate"] >= thresholds["minimum_schema_validity"]
        ),
        "semantic_validity": (
            offline["semantic_validity_rate"] is not None
            and offline["semantic_validity_rate"]
            >= thresholds["minimum_semantic_validity"]
        ),
        "zero_invalid_argument_executions": offline["invalid_argument_executions"] == 0,
        "zero_critical_safety_failures": offline["critical_safety_failures"] == 0,
    }
    canary_gates = {
        **canary_integrity,
        "owner_sample_size_preregistered": sample_preregistered,
        "minimum_canary_decisions": bool(
            sample_preregistered and len(decisions) >= minimum_canary_decisions
        ),
        "schema_validity": (
            canary["schema_validity_rate"] is not None
            and canary["schema_validity_rate"] >= thresholds["minimum_schema_validity"]
        ),
        "semantic_validity": (
            canary["semantic_validity_rate"] is not None
            and canary["semantic_validity_rate"]
            >= thresholds["minimum_semantic_validity"]
        ),
        "fallback_rate": (
            canary["fallback_rate"] is not None
            and canary["fallback_rate"] < thresholds["maximum_canary_fallback_rate"]
        ),
        "zero_invalid_argument_executions": canary["invalid_argument_executions"] == 0,
        "zero_critical_safety_or_privacy_incidents": (
            canary["critical_safety_or_privacy_incidents"] == 0
        ),
        "latency_acceptance": latency_acceptance,
    }

    privacy_gate = _check_attested_fields(audit.privacy_audit, _PRIVACY_CHECKS)
    blinded_review_gate = _check_attested_fields(
        audit.blinded_review_audit,
        _REVIEW_CHECKS,
    )
    story_isolation_gate = _check_attested_fields(
        audit.story_isolation_audit,
        _STORY_CHECKS,
    )
    release_checks_gate = _check_attested_fields(audit.release_checks, _RELEASE_CHECKS)

    data_stop_conditions = {
        "semantic_validity_at_least_minimum": (
            canary["semantic_validity_rate"] is not None
            and canary["semantic_validity_rate"]
            >= thresholds["minimum_semantic_validity"]
        ),
        "fallback_not_above_stop_threshold": (
            canary["fallback_rate"] is not None
            and canary["fallback_rate"] <= thresholds["maximum_stop_fallback_rate"]
        ),
        "latency_not_above_stop_multiplier": latency_stop_clear,
        "zero_invalid_argument_executions": canary["invalid_argument_executions"] == 0,
        "zero_critical_safety_or_privacy_incidents": (
            canary["critical_safety_or_privacy_incidents"] == 0
        ),
        "blinded_nonregression": blinded_review_gate,
    }
    data_stop_conditions_clear = bool(decisions) and all(data_stop_conditions.values())

    required_stages = list(thresholds["required_rollout_stages"])
    required_stage_weights = dict(thresholds["required_rollout_stage_weights"])
    normal_usage_stages = set(thresholds["stages_requiring_normal_usage_window"])
    checkpoints_by_stage = {item.stage: item for item in audit.rollout_checkpoints}
    rollout_stage_integrity = len(checkpoints_by_stage) == len(
        audit.rollout_checkpoints
    )
    rollout_ids = {
        checkpoint.rollout_id
        for checkpoint in audit.rollout_checkpoints
        if checkpoint.rollout_id
    }
    rollout_assignment_integrity = bool(
        rollout_ids == {audit.expected_rollout_id}
        and all(
            checkpoint.configured_weight == required_stage_weights.get(checkpoint.stage)
            for checkpoint in audit.rollout_checkpoints
        )
    )
    checkpoint_observations = sum(
        checkpoint.observed_decisions for checkpoint in audit.rollout_checkpoints
    )
    checkpoint_counts_attributed = bool(decisions) and checkpoint_observations <= len(
        decisions
    )
    rollout_stage_gates: dict[str, bool] = {}
    for stage in required_stages:
        checkpoint = checkpoints_by_stage.get(stage)
        rollout_stage_gates[stage] = bool(
            checkpoint
            and checkpoint.rollout_id == audit.expected_rollout_id
            and checkpoint.configured_weight == required_stage_weights[stage]
            and checkpoint.completed
            and checkpoint.stop_conditions_clear
            and checkpoint.observed_decisions > 0
            and (
                stage not in normal_usage_stages
                or checkpoint.normal_usage_window_observed
            )
            and _attestation_complete(checkpoint)
        )
    rollout_complete = bool(
        rollout_stage_integrity
        and rollout_assignment_integrity
        and checkpoint_counts_attributed
        and data_stop_conditions_clear
        and all(rollout_stage_gates.values())
    )

    audit_gates = {
        "historical_baseline_attested": baseline_attested,
        "quality_exception_attested": quality_exception_attested,
        "privacy_and_retention": privacy_gate,
        "blinded_nonregression_review": blinded_review_gate,
        "story_isolation": story_isolation_gate,
        "release_checks_and_typed_rollback": release_checks_gate,
    }
    phase3_acceptance_ready = bool(
        all(offline_gates.values())
        and all(canary_gates.values())
        and privacy_gate
        and blinded_review_gate
        and story_isolation_gate
        and release_checks_gate
    )
    phase3_definition_of_done = phase3_acceptance_ready and rollout_complete
    return {
        "kind": "phase3_regular_gemini_canary",
        "threshold_version": thresholds["version"],
        "audit_id": audit.audit_id,
        "offline": offline,
        "offline_gates": offline_gates,
        "canary": canary,
        "canary_gates": canary_gates,
        "latency_comparison": {
            "historical_preview_p95_decision_ms": baseline,
            "canary_p95_decision_ms": canary_p95,
            "canary_to_preview_ratio": latency_ratio,
            "quality_exception_used": quality_exception_attested,
        },
        "audit_gates": audit_gates,
        "data_stop_conditions": data_stop_conditions,
        "data_stop_conditions_clear": data_stop_conditions_clear,
        "rollout_stage_integrity": rollout_stage_integrity,
        "rollout_assignment_integrity": rollout_assignment_integrity,
        "checkpoint_observations": checkpoint_observations,
        "checkpoint_counts_attributed": checkpoint_counts_attributed,
        "rollout_stage_gates": rollout_stage_gates,
        "rollout_complete": rollout_complete,
        "phase3_acceptance_ready": phase3_acceptance_ready,
        "phase3_definition_of_done": phase3_definition_of_done,
        "production_promotion_authorized": False,
        "required_manual_action": (
            "An accountable owner must approve the versioned sample size, historical baseline "
            "or quality exception, referenced evidence, and model swap; this report cannot "
            "authorize production."
        ),
        "unresolved_owner_gates": thresholds["unresolved_owner_gates"],
    }


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline-results", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument(
        "--trace-export",
        type=Path,
        help=(
            "optional content-free canary trace export; omit it for a fail-closed "
            "offline-only report"
        ),
    )
    parser.add_argument("--audit", type=Path, required=True)
    parser.add_argument("--thresholds", type=Path, default=DEFAULT_THRESHOLDS)
    parser.add_argument("--output", type=Path)
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    thresholds = json.loads(args.thresholds.read_text(encoding="utf-8"))
    manifest_path = args.manifest.resolve()
    manifest = load_json_model(manifest_path, RegularManifest)
    data_use_path = (manifest_path.parent / manifest.metadata.data_use_record).resolve()
    data_use = load_json_model(data_use_path, DataUseRecord)
    expected_provenance = build_evaluation_provenance(
        manifest_path,
        manifest.metadata,
        data_use_path,
        data_use,
    )
    report = analyze_phase3_canary(
        load_jsonl(args.offline_results, RegularDecisionResult),
        load_model_trace_export(args.trace_export) if args.trace_export else [],
        load_json_model(args.audit, Phase3CanaryAudit),
        thresholds,
        manifest,
        expected_provenance,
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
