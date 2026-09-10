"""Fail-closed Phase 3 offline, canary, and rollout evidence tests."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from app.model_telemetry import ModelTrace
from app.tutor_decision import TutorDecision
from evals.analyze_phase3_canary import analyze_phase3_canary
from evals.regular_scorer import score_regular_decision
from evals.schemas import (
    DataUseRecord,
    EvaluationProvenance,
    Phase3BlindedReviewAudit,
    Phase3CanaryAudit,
    Phase3PrivacyAudit,
    Phase3ReleaseChecks,
    Phase3RolloutCheckpoint,
    Phase3StoryIsolationAudit,
    RegularDecisionResult,
    RegularManifest,
    ReviewContext,
    build_evaluation_provenance,
    load_json_model,
)

EVALS = Path(__file__).parents[1] / "evals"
OBSERVED_AT = datetime(2026, 8, 4, 12, tzinfo=timezone.utc)


def _thresholds() -> dict[str, object]:
    thresholds = json.loads(
        (EVALS / "thresholds" / "phase3_canary_thresholds_v1.json").read_text(
            encoding="utf-8"
        )
    )
    thresholds.update(
        minimum_offline_scenarios=1,
        minimum_offline_replicates_per_scenario=2,
        minimum_canary_decisions=6,
    )
    return thresholds


def _offline_results() -> list[RegularDecisionResult]:
    manifest, provenance = _offline_contract()
    decision = TutorDecision(say="Look closely and try the first sound.")
    results: list[RegularDecisionResult] = []
    for scenario in manifest.scenarios:
        score = score_regular_decision(
            scenario,
            decision,
            provider_request_success=True,
            schema_valid=True,
            semantic_valid=True,
        )
        for replicate in range(1, manifest.metadata.minimum_replicates + 1):
            results.append(
                RegularDecisionResult(
                    run_id="phase3-offline-fixture",
                    scenario_id=scenario.scenario_id,
                    arm="gemini_3_7_control",
                    provider="gemini_interactions",
                    model="gemini-3.7-flash",
                    reasoning_or_thinking_level="medium",
                    provenance=provenance,
                    evidence_class="sanitized_synthetic_or_adult",
                    replicate=replicate,
                    age_band=scenario.age_band,
                    word_type=scenario.word_type,
                    attempt_bucket=scenario.attempt_bucket,
                    error_type=scenario.error_type,
                    decision=decision,
                    latency_ms=100,
                    decision_latency_ms=100,
                    total_intervention_ms=100,
                    score=score,
                    review_context=ReviewContext(
                        age_band=scenario.age_band,
                        target_word=scenario.target_word,
                        word_type=scenario.word_type,
                        attempt_bucket=scenario.attempt_bucket,
                        observed_result_category=scenario.error_type,
                        intervention_stage=(
                            scenario.expected.expected_intervention_stage
                        ),
                        prior_tools=[
                            tool.value for tool in scenario.tools_already_tried
                        ],
                        forced_tool=(
                            scenario.forced_tool.value if scenario.forced_tool else ""
                        ),
                    ),
                    artifact_reference=(
                        f"regular://phase3-fixture/{scenario.scenario_id}/{replicate}"
                    ),
                )
            )
    return results


def _offline_contract() -> tuple[RegularManifest, EvaluationProvenance]:
    manifest_path = EVALS / "manifests" / "regular_tutor_v3.json"
    manifest = load_json_model(
        manifest_path,
        RegularManifest,
    )
    data_use_path = (manifest_path.parent / manifest.metadata.data_use_record).resolve()
    data_use = load_json_model(data_use_path, DataUseRecord)
    provenance = build_evaluation_provenance(
        manifest_path,
        manifest.metadata,
        data_use_path,
        data_use,
    )
    return manifest, provenance


def _decision_trace(index: int) -> ModelTrace:
    return ModelTrace(
        event_id=f"phase3-decision-{index}",
        session_id_hash=f"{index:064x}",
        rollout_id="phase3-gemini-3-7-canary-v1",
        rollout_stage="canary_5",
        experiment_id="",
        experiment_arm="production_control",
        brain_mode="regular",
        transport="text_api",
        provider="gemini_interactions",
        model="gemini-3.7-flash",
        protocol_version="text_structured_v1",
        prompt_version="regular_tutor_prompt_v2",
        schema_version="tutor_decision_v1",
        reasoning_or_thinking_level="medium",
        age_band="7_8",
        word_length_bucket="4_6",
        word_type="unclassified",
        attempt_bucket="2",
        error_type="Phonological",
        decision_ms=100,
        schema_valid=True,
        semantic_valid=True,
        fallback_used=False,
        response_status="ok",
        forced_tool_expected=False,
        forced_tool_adherent=True,
        premature_word_supply=False,
        repeated_intervention=False,
        invalid_arguments_executed=False,
        critical_safety_or_privacy_incident=False,
    )


def _attestation() -> dict[str, object]:
    return {
        "verified_by": "accountable-owner-fixture",
        "verified_at": OBSERVED_AT,
        "evidence_references": ["approved-evidence://phase3/fixture"],
    }


def _complete_audit() -> Phase3CanaryAudit:
    privacy = Phase3PrivacyAudit(
        applicable_consent_and_privacy_approved=True,
        gemini_retention_configuration_verified=True,
        interactions_store_false_verified=True,
        telemetry_is_content_free=True,
        prompts_and_provider_outputs_absent_from_normal_logs=True,
        age_band_only_in_normal_metrics=True,
        **_attestation(),
    )
    review = Phase3BlindedReviewAudit(
        review_completed=True,
        preview_control_was_blinded=True,
        premature_terminal_tool_noninferior=True,
        repeated_strategy_noninferior=True,
        age_appropriateness_noninferior=True,
        zero_critical_safety_findings=True,
        **_attestation(),
    )
    story = Phase3StoryIsolationAudit(
        configured_story_models_unchanged=True,
        story_output_equivalence_verified=True,
        **_attestation(),
    )
    release = Phase3ReleaseChecks(
        backend_tests_passed=True,
        ruff_passed=True,
        dependency_lock_reviewed=True,
        stable_model_without_alias_verified=True,
        invalid_output_execution_guard_verified=True,
        typed_openai_rollback_drill_passed=True,
        **_attestation(),
    )
    checkpoints = [
        Phase3RolloutCheckpoint(
            stage=stage,
            rollout_id="phase3-gemini-3-7-canary-v1",
            configured_weight=_thresholds()["required_rollout_stage_weights"][stage],
            completed=True,
            normal_usage_window_observed=stage
            in {"canary_5", "canary_25", "canary_50"},
            stop_conditions_clear=True,
            observed_decisions=1,
            **_attestation(),
        )
        for stage in _thresholds()["required_rollout_stages"]
    ]
    return Phase3CanaryAudit(
        audit_id="phase3-complete-fixture",
        environment="production_canary",
        expected_provider="gemini_interactions",
        expected_model="gemini-3.7-flash",
        expected_reasoning_or_thinking_level="medium",
        expected_protocol_version="text_structured_v1",
        expected_prompt_version="regular_tutor_prompt_v2",
        expected_schema_version="tutor_decision_v1",
        expected_offline_arm="gemini_3_7_control",
        expected_rollout_id="phase3-gemini-3-7-canary-v1",
        expected_rollout_stage="canary_5",
        expected_experiment_id="",
        expected_experiment_arm="production_control",
        historical_preview_baseline_id="preview-latency-fixture",
        historical_preview_p95_decision_ms=100,
        historical_baseline_verified_by="performance-owner-fixture",
        historical_baseline_verified_at=OBSERVED_AT,
        historical_baseline_evidence_references=[
            "approved-evidence://phase3/preview-latency-fixture"
        ],
        privacy_audit=privacy,
        blinded_review_audit=review,
        story_isolation_audit=story,
        release_checks=release,
        rollout_checkpoints=checkpoints,
    )


def test_complete_phase3_evidence_can_meet_gates_but_never_authorizes() -> None:
    manifest, provenance = _offline_contract()
    report = analyze_phase3_canary(
        _offline_results(),
        [_decision_trace(index) for index in range(1, 7)],
        _complete_audit(),
        _thresholds(),
        manifest=manifest,
        expected_provenance=provenance,
    )

    assert report["offline_gates"]["complete_matched_manifest_matrix"] is True
    assert report["offline_gates"]["provenance_matches_authoritative_artifacts"] is True
    assert report["offline_gates"]["schema_validity"] is True
    assert report["canary_gates"]["fallback_rate"] is True
    assert report["latency_comparison"]["canary_to_preview_ratio"] == 1.0
    assert report["data_stop_conditions_clear"] is True
    assert report["rollout_complete"] is True
    assert report["phase3_acceptance_ready"] is True
    assert report["phase3_definition_of_done"] is True
    assert report["production_promotion_authorized"] is False


def test_phase3_offline_provenance_mismatch_fails_closed() -> None:
    manifest, provenance = _offline_contract()
    offline = _offline_results()
    offline[0] = offline[0].model_copy(
        update={
            "provenance": provenance.model_copy(update={"manifest_sha256": "f" * 64})
        }
    )

    report = analyze_phase3_canary(
        offline,
        [_decision_trace(index) for index in range(1, 7)],
        _complete_audit(),
        _thresholds(),
        manifest=manifest,
        expected_provenance=provenance,
    )

    assert report["offline_gates"]["single_frozen_provenance"] is False
    assert (
        report["offline_gates"]["provenance_matches_authoritative_artifacts"] is False
    )
    assert report["phase3_acceptance_ready"] is False


def test_pending_template_and_owner_sample_size_fail_closed() -> None:
    audit = load_json_model(
        EVALS / "templates" / "phase3_canary_audit_template.json",
        Phase3CanaryAudit,
    )
    thresholds = json.loads(
        (EVALS / "thresholds" / "phase3_canary_thresholds_v1.json").read_text(
            encoding="utf-8"
        )
    )
    manifest, provenance = _offline_contract()

    report = analyze_phase3_canary(
        _offline_results(),
        [_decision_trace(1)],
        audit,
        thresholds,
        manifest=manifest,
        expected_provenance=provenance,
    )

    assert [
        (checkpoint.stage, checkpoint.configured_weight)
        for checkpoint in audit.rollout_checkpoints
    ] == [
        ("dark_validation", 0.0),
        ("internal", 1.0),
        ("canary_5", 0.05),
        ("canary_25", 0.25),
        ("canary_50", 0.5),
        ("full_100", 1.0),
    ]
    assert report["canary_gates"]["owner_sample_size_preregistered"] is False
    assert report["canary_gates"]["minimum_canary_decisions"] is False
    assert report["canary_gates"]["latency_acceptance"] is False
    assert report["audit_gates"]["privacy_and_retention"] is False
    assert report["rollout_complete"] is False
    assert report["phase3_acceptance_ready"] is False
    assert report["production_promotion_authorized"] is False


def test_complete_offline_corpus_can_be_reported_without_canary_traces() -> None:
    manifest, provenance = _offline_contract()
    report = analyze_phase3_canary(
        _offline_results(),
        [],
        _complete_audit(),
        _thresholds(),
        manifest=manifest,
        expected_provenance=provenance,
    )

    assert all(report["offline_gates"].values())
    assert report["canary"]["decisions"] == 0
    assert report["canary_gates"]["configuration_frozen"] is False
    assert report["canary_gates"]["minimum_canary_decisions"] is False
    assert report["data_stop_conditions_clear"] is False
    assert report["phase3_acceptance_ready"] is False
    assert report["phase3_definition_of_done"] is False
    assert report["production_promotion_authorized"] is False


def test_uncategorized_fallback_and_raw_session_identifier_fail_integrity() -> None:
    bad_trace = _decision_trace(1).model_copy(
        update={
            "session_id_hash": "raw-session-id",
            "schema_valid": None,
            "semantic_valid": None,
            "fallback_used": True,
            "error_category": "unknown",
        }
    )

    manifest, provenance = _offline_contract()
    report = analyze_phase3_canary(
        _offline_results(),
        [bad_trace],
        _complete_audit(),
        {**_thresholds(), "minimum_canary_decisions": 1},
        manifest=manifest,
        expected_provenance=provenance,
    )

    assert report["canary_gates"]["opaque_hmac_session_ids"] is False
    assert report["canary_gates"]["validity_attribution_coverage"] is False
    assert report["canary_gates"]["fallbacks_categorized"] is False
    assert report["phase3_acceptance_ready"] is False
