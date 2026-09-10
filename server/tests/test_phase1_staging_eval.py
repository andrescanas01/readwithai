"""Fail-closed Phase 1 staging and parity evidence tests."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

from evals.analyze_phase1_staging import analyze_phase1_staging
from evals.schemas import (
    Phase1PrivacyRequestAudit,
    Phase1ReleaseChecks,
    Phase1RolloutCheckpoint,
    Phase1StagingAttempt,
    Phase1StagingAudit,
    Phase1WebRTCParityAudit,
    load_json_model,
)

EVALS = Path(__file__).parents[1] / "evals"
THRESHOLDS = json.loads(
    (EVALS / "thresholds" / "phase1_staging_thresholds_v1.json").read_text(
        encoding="utf-8"
    )
)
OBSERVED_AT = datetime(2026, 8, 4, 12, tzinfo=timezone.utc)


def _attempt(
    sequence: int,
    *,
    start_success: bool = True,
    healthy: bool = True,
    interruption_expected: bool = False,
) -> Phase1StagingAttempt:
    return Phase1StagingAttempt(
        sequence=sequence,
        attempt_id=f"attempt-{sequence:03d}",
        observed_at=OBSERVED_AT + timedelta(minutes=sequence),
        session_id_hash=f"{sequence:064x}",
        model="gpt-realtime-2.1",
        reasoning_effort="low",
        voice="coral",
        audio_format="audio/pcm",
        audio_rate_hz=24_000,
        transcription_model="gpt-4o-mini-transcribe",
        protocol_version="openai_realtime_ga_2026_05",
        prompt_version="realtime_prompt_v1_ga",
        connection_success=start_success,
        session_configuration_success=start_success,
        session_configuration_ms=500 if start_success else None,
        episode_completed=start_success and healthy,
        failure_category="" if start_success and healthy else "staging_transport_failure",
        interruption_expected=interruption_expected,
        interruption_stop_ms=300 if interruption_expected else None,
    )


def _attestation() -> dict[str, object]:
    return {
        "verified_by": "staging-owner-fixture",
        "verified_at": OBSERVED_AT,
        "evidence_references": ["approved-evidence://phase1/fixture"],
    }


def _complete_audit() -> Phase1StagingAudit:
    privacy = Phase1PrivacyRequestAudit(
        openai_zdr_verified=True,
        safety_identifier_header_verified=True,
        safety_identifier_is_backend_hmac=True,
        standard_api_key_not_returned_or_logged=True,
        secrets_and_provider_bodies_redacted=True,
        no_prompt_transcript_or_pcm_in_normal_logs=True,
        **_attestation(),
    )
    webrtc = Phase1WebRTCParityAudit(
        session_acknowledged_before_ready=True,
        initial_response_once=True,
        hesitation_not_cut_off=True,
        segmented_speech_reaches_model=True,
        empty_or_noise_creates_no_turn=True,
        valid_tool_updates_ui_then_vocalizes=True,
        duplicate_tool_executes_once=True,
        tutor_audio_suppresses_scorer=True,
        local_asr_interrupts_and_advances_once=True,
        skip_or_max_turns_returns_to_regular=True,
        provider_failure_cleans_resources=True,
        refresh_or_disconnect_releases_resources=True,
        normal_logs_are_content_free=True,
        devices=["laptop", "mobile"],
        browsers=["Chrome", "Safari"],
        playback_modes=["headphones", "speakers"],
        **_attestation(),
    )
    release = Phase1ReleaseChecks(
        backend_tests_passed=True,
        ruff_passed=True,
        typescript_passed=True,
        client_build_passed=True,
        forbidden_beta_scan_passed=True,
        realtime_kill_switch_drill_passed=True,
        **_attestation(),
    )
    checkpoints = [
        Phase1RolloutCheckpoint(
            stage=stage,
            rollout_id=(
                "phase1-ga-rollout-v1"
                if stage != "disabled_validation"
                else ""
            ),
            configured_weight=THRESHOLDS["required_rollout_stage_weights"][stage],
            eligible_sessions_observed=(
                0 if stage == "disabled_validation" else 100
            ),
            completed=True,
            normal_usage_day_observed=stage in {"canary_5", "canary_25"},
            stop_conditions_clear=True,
            **_attestation(),
        )
        for stage in THRESHOLDS["required_rollout_stages"]
    ]
    return Phase1StagingAudit(
        audit_id="phase1-fixture",
        expected_model="gpt-realtime-2.1",
        expected_reasoning_effort="low",
        expected_voice="coral",
        expected_audio_format="audio/pcm",
        expected_audio_rate_hz=24_000,
        expected_transcription_model="gpt-4o-mini-transcribe",
        expected_protocol_version="openai_realtime_ga_2026_05",
        expected_prompt_version="realtime_prompt_v1_ga",
        privacy_request_audit=privacy,
        webrtc_parity_audit=webrtc,
        release_checks=release,
        rollout_checkpoints=checkpoints,
    )


def test_phase1_evaluator_passes_complete_evidence_but_never_authorizes_release() -> None:
    attempts = [
        _attempt(
            sequence,
            start_success=sequence != 1,
            interruption_expected=2 <= sequence <= 31,
        )
        for sequence in range(1, 101)
    ]

    report = analyze_phase1_staging(attempts, _complete_audit(), THRESHOLDS)

    assert report["start_success_rate"] == 0.99
    assert report["maximum_consecutive_healthy_episodes"] == 99
    assert report["server_side_acceptance_ready"] is True
    assert report["webrtc_parity_gate"] is True
    assert report["rollout_assignment_integrity"] is True
    assert report["rollout_complete"] is True
    assert report["phase1_definition_of_done"] is True
    assert report["production_promotion_authorized"] is False


def test_phase1_template_and_broken_streak_fail_closed() -> None:
    template = load_json_model(
        EVALS / "templates" / "phase1_staging_audit_template.json",
        Phase1StagingAudit,
    )
    attempts = [
        _attempt(
            sequence,
            healthy=sequence % 29 != 0,
            interruption_expected=sequence <= 30,
        )
        for sequence in range(1, 101)
    ]

    report = analyze_phase1_staging(attempts, template, THRESHOLDS)

    assert [
        (checkpoint.stage, checkpoint.configured_weight)
        for checkpoint in template.rollout_checkpoints
    ] == [
        ("disabled_validation", 0.0),
        ("internal", 1.0),
        ("canary_5", 0.05),
        ("canary_25", 0.25),
        ("full_100", 1.0),
    ]
    assert report["maximum_consecutive_healthy_episodes"] == 28
    assert report["staging_gates"]["minimum_consecutive_healthy_episodes"] is False
    assert report["staging_gates"]["configuration_frozen"] is False
    assert report["server_side_acceptance_ready"] is False
    assert report["webrtc_parity_gate"] is False
    assert report["rollout_complete"] is False
    assert report["production_promotion_authorized"] is False


def test_phase1_attempt_rejects_raw_or_incomplete_evidence() -> None:
    payload = _attempt(1).model_dump()
    payload["session_id_hash"] = "raw-session-id"
    with pytest.raises(ValidationError, match="session_id_hash"):
        Phase1StagingAttempt.model_validate(payload)

    payload = _attempt(1).model_dump()
    payload.update(
        connection_success=False,
        session_configuration_success=False,
        session_configuration_ms=None,
        episode_completed=False,
        failure_category="unknown",
    )
    with pytest.raises(ValidationError, match="specific failure category"):
        Phase1StagingAttempt.model_validate(payload)

    payload = _attempt(1).model_dump()
    payload.update(interruption_expected=True, interruption_stop_ms=None)
    with pytest.raises(ValidationError, match="stop-latency"):
        Phase1StagingAttempt.model_validate(payload)


def test_phase1_rollout_checkpoint_rejects_mislabeled_percentage() -> None:
    audit = _complete_audit()
    checkpoints = [
        checkpoint.model_copy(
            update={"configured_weight": 0.25}
            if checkpoint.stage == "canary_5"
            else {}
        )
        for checkpoint in audit.rollout_checkpoints
    ]
    report = analyze_phase1_staging(
        [_attempt(sequence, interruption_expected=sequence <= 30) for sequence in range(1, 101)],
        audit.model_copy(update={"rollout_checkpoints": checkpoints}),
        THRESHOLDS,
    )

    assert report["rollout_assignment_integrity"] is False
    assert report["rollout_stage_gates"]["canary_5"] is False
    assert report["rollout_complete"] is False
