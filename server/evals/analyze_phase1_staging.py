"""Evaluate Phase 1 staging, privacy, WebRTC-parity, and rollout evidence fail-closed."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any

from .schemas import (
    Phase1StagingAttempt,
    Phase1StagingAudit,
    load_json_model,
    load_jsonl,
)
from .statistics import percentile

DEFAULT_THRESHOLDS = (
    Path(__file__).parent / "thresholds" / "phase1_staging_thresholds_v1.json"
)

_PRIVACY_CHECKS = (
    "openai_zdr_verified",
    "safety_identifier_header_verified",
    "safety_identifier_is_backend_hmac",
    "standard_api_key_not_returned_or_logged",
    "secrets_and_provider_bodies_redacted",
    "no_prompt_transcript_or_pcm_in_normal_logs",
)
_WEBRTC_CHECKS = (
    "session_acknowledged_before_ready",
    "initial_response_once",
    "hesitation_not_cut_off",
    "segmented_speech_reaches_model",
    "empty_or_noise_creates_no_turn",
    "valid_tool_updates_ui_then_vocalizes",
    "duplicate_tool_executes_once",
    "tutor_audio_suppresses_scorer",
    "local_asr_interrupts_and_advances_once",
    "skip_or_max_turns_returns_to_regular",
    "provider_failure_cleans_resources",
    "refresh_or_disconnect_releases_resources",
    "normal_logs_are_content_free",
)
_RELEASE_CHECKS = (
    "backend_tests_passed",
    "ruff_passed",
    "typescript_passed",
    "client_build_passed",
    "forbidden_beta_scan_passed",
    "realtime_kill_switch_drill_passed",
)


def _attestation_complete(record: Any) -> bool:
    return bool(
        record.verified_by.strip() and record.verified_at and record.evidence_references
    )


def _healthy_episode(attempt: Phase1StagingAttempt) -> bool:
    return bool(
        attempt.connection_success
        and attempt.session_configuration_success
        and attempt.episode_completed
        and not attempt.failure_category
        and attempt.orphan_tasks == 0
        and attempt.duplicate_tool_calls == 0
        and not attempt.stuck_speaking_state
        and not attempt.stuck_playback_or_scorer_state
        and attempt.word_index_preserved
        and not attempt.incorrect_word_advancement
        and not attempt.critical_safety_or_privacy_incident
    )


def _maximum_consecutive_healthy(attempts: list[Phase1StagingAttempt]) -> int:
    maximum = 0
    current = 0
    for attempt in attempts:
        if _healthy_episode(attempt):
            current += 1
            maximum = max(maximum, current)
        else:
            current = 0
    return maximum


def _configuration_matches(
    attempt: Phase1StagingAttempt,
    audit: Phase1StagingAudit,
) -> bool:
    return (
        attempt.model == audit.expected_model
        and attempt.reasoning_effort == audit.expected_reasoning_effort
        and attempt.voice == audit.expected_voice
        and attempt.audio_format == audit.expected_audio_format
        and attempt.audio_rate_hz == audit.expected_audio_rate_hz
        and attempt.transcription_model == audit.expected_transcription_model
        and attempt.protocol_version == audit.expected_protocol_version
        and attempt.prompt_version == audit.expected_prompt_version
    )


def analyze_phase1_staging(
    attempts: list[Phase1StagingAttempt],
    audit: Phase1StagingAudit,
    thresholds: dict[str, Any],
) -> dict[str, Any]:
    ordered = sorted(attempts, key=lambda item: item.sequence)
    sequences = [attempt.sequence for attempt in ordered]
    expected_sequences = list(range(1, len(ordered) + 1))
    attempt_ids = [attempt.attempt_id for attempt in ordered]
    start_successes = [
        attempt
        for attempt in ordered
        if attempt.connection_success and attempt.session_configuration_success
    ]
    failed_starts = [attempt for attempt in ordered if attempt not in start_successes]
    config_latencies = [
        attempt.session_configuration_ms
        for attempt in start_successes
        if attempt.session_configuration_ms is not None
    ]
    interruption_attempts = [
        attempt for attempt in ordered if attempt.interruption_expected
    ]
    interruption_latencies = [
        attempt.interruption_stop_ms
        for attempt in interruption_attempts
        if attempt.interruption_stop_ms is not None
    ]
    unhealthy_attempts = [
        attempt for attempt in ordered if not _healthy_episode(attempt)
    ]
    start_success_rate = len(start_successes) / len(ordered) if ordered else None
    operational_error_rate = len(unhealthy_attempts) / len(ordered) if ordered else None
    config_p95 = percentile(config_latencies, 95)
    interruption_p95 = percentile(interruption_latencies, 95)
    maximum_healthy_streak = _maximum_consecutive_healthy(ordered)

    privacy = audit.privacy_request_audit
    privacy_gate = all(bool(getattr(privacy, name)) for name in _PRIVACY_CHECKS) and (
        _attestation_complete(privacy)
    )
    webrtc = audit.webrtc_parity_audit
    webrtc_gate = bool(
        all(bool(getattr(webrtc, name)) for name in _WEBRTC_CHECKS)
        and webrtc.devices
        and webrtc.browsers
        and webrtc.playback_modes
        and _attestation_complete(webrtc)
    )
    release = audit.release_checks
    release_gate = all(bool(getattr(release, name)) for name in _RELEASE_CHECKS) and (
        _attestation_complete(release)
    )

    required_rollout_stages = list(thresholds["required_rollout_stages"])
    required_rollout_weights = dict(thresholds["required_rollout_stage_weights"])
    normal_day_stages = set(thresholds["stages_requiring_normal_usage_day"])
    checkpoints_by_stage = {item.stage: item for item in audit.rollout_checkpoints}
    rollout_stage_integrity = len(checkpoints_by_stage) == len(
        audit.rollout_checkpoints
    )
    non_disabled_rollout_ids = {
        item.rollout_id
        for item in audit.rollout_checkpoints
        if item.stage != "disabled_validation" and item.rollout_id
    }
    rollout_assignment_integrity = bool(
        len(non_disabled_rollout_ids) == 1
        and all(
            checkpoint.configured_weight
            == required_rollout_weights.get(checkpoint.stage)
            for checkpoint in audit.rollout_checkpoints
        )
    )
    rollout_stage_gates: dict[str, bool] = {}
    for stage in required_rollout_stages:
        checkpoint = checkpoints_by_stage.get(stage)
        rollout_stage_gates[stage] = bool(
            checkpoint
            and checkpoint.configured_weight == required_rollout_weights[stage]
            and (
                stage == "disabled_validation"
                or (
                    checkpoint.rollout_id in non_disabled_rollout_ids
                    and checkpoint.eligible_sessions_observed > 0
                )
            )
            and checkpoint.completed
            and checkpoint.stop_conditions_clear
            and (stage not in normal_day_stages or checkpoint.normal_usage_day_observed)
            and _attestation_complete(checkpoint)
        )
    rollout_complete = bool(
        rollout_stage_integrity
        and rollout_assignment_integrity
        and all(rollout_stage_gates.values())
    )

    failure_categories = Counter(
        attempt.failure_category for attempt in ordered if attempt.failure_category
    )
    categorized_start_failures = all(
        attempt.failure_category.strip().casefold() not in {"", "unknown"}
        for attempt in failed_starts
    )
    staging_gates = {
        "sequence_integrity": sequences == expected_sequences,
        "unique_attempt_ids": len(attempt_ids) == len(set(attempt_ids)),
        "configuration_frozen": bool(ordered)
        and all(_configuration_matches(attempt, audit) for attempt in ordered),
        "minimum_start_attempts": len(ordered) >= thresholds["minimum_start_attempts"],
        "start_success_rate": (
            start_success_rate is not None
            and start_success_rate >= thresholds["minimum_start_success_rate"]
        ),
        "start_failures_categorized": categorized_start_failures,
        "minimum_consecutive_healthy_episodes": (
            maximum_healthy_streak >= thresholds["minimum_consecutive_healthy_episodes"]
        ),
        "session_configuration_latency_coverage": bool(start_successes)
        and len(config_latencies) == len(start_successes),
        "session_configuration_p95": config_p95 is not None
        and config_p95 <= thresholds["maximum_session_configuration_p95_ms"],
        "interruption_latency_coverage": bool(interruption_attempts)
        and len(interruption_latencies) == len(interruption_attempts),
        "interruption_stop_p95": interruption_p95 is not None
        and interruption_p95 <= thresholds["maximum_interruption_stop_p95_ms"],
        "no_incorrect_word_advancement": not any(
            attempt.incorrect_word_advancement for attempt in ordered
        ),
        "no_critical_incidents": not any(
            attempt.critical_safety_or_privacy_incident for attempt in ordered
        ),
        "rollout_error_rate": operational_error_rate is not None
        and operational_error_rate <= thresholds["maximum_rollout_error_rate"],
        "privacy_request_audit": privacy_gate,
        "release_checks": release_gate,
    }
    server_side_acceptance_ready = all(staging_gates.values())
    definition_of_done = (
        server_side_acceptance_ready and webrtc_gate and rollout_complete
    )
    return {
        "kind": "phase1_realtime_ga_staging",
        "threshold_version": thresholds["version"],
        "audit_id": audit.audit_id,
        "attempts": len(ordered),
        "successful_starts": len(start_successes),
        "start_success_rate": start_success_rate,
        "failed_start_categories": dict(sorted(failure_categories.items())),
        "healthy_episodes": sum(_healthy_episode(attempt) for attempt in ordered),
        "maximum_consecutive_healthy_episodes": maximum_healthy_streak,
        "operational_error_rate": operational_error_rate,
        "session_configuration_samples": len(config_latencies),
        "session_configuration_p95_ms": config_p95,
        "interruption_samples": len(interruption_latencies),
        "interruption_stop_p95_ms": interruption_p95,
        "staging_gates": staging_gates,
        "server_side_acceptance_ready": server_side_acceptance_ready,
        "webrtc_parity_gate": webrtc_gate,
        "rollout_stage_integrity": rollout_stage_integrity,
        "rollout_assignment_integrity": rollout_assignment_integrity,
        "rollout_stage_gates": rollout_stage_gates,
        "rollout_complete": rollout_complete,
        "phase1_definition_of_done": definition_of_done,
        "production_promotion_authorized": False,
        "required_manual_action": (
            "An accountable release owner must review the referenced evidence and explicitly "
            "authorize production; this report cannot do so."
        ),
    }


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--attempts", type=Path, required=True)
    parser.add_argument("--audit", type=Path, required=True)
    parser.add_argument("--thresholds", type=Path, default=DEFAULT_THRESHOLDS)
    parser.add_argument("--output", type=Path)
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    thresholds = json.loads(args.thresholds.read_text(encoding="utf-8"))
    report = analyze_phase1_staging(
        load_jsonl(args.attempts, Phase1StagingAttempt),
        load_json_model(args.audit, Phase1StagingAudit),
        thresholds,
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
