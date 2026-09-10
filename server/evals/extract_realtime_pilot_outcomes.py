"""Convert content-free Realtime episode traces into Phase 2 pilot outcomes."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path

from app.model_telemetry import ModelTrace

from .extract_regular_live_outcomes import load_model_trace_export
from .schemas import RealtimePilotOutcome

_PROVIDER_ERROR_CATEGORIES = {
    "api_error",
    "connection_error",
    "provider_error",
    "remote_close",
    "session_configuration_error",
    "timeout",
}


def _required_bool(trace: ModelTrace, field_name: str) -> bool:
    value = getattr(trace, field_name)
    if value is None:
        raise ValueError(f"Realtime episode trace is missing {field_name}")
    return bool(value)


def _required_int(trace: ModelTrace, field_name: str) -> int:
    value = getattr(trace, field_name)
    if value is None:
        raise ValueError(f"Realtime episode trace is missing {field_name}")
    return int(value)


def realtime_pilot_outcome_from_trace(trace: ModelTrace) -> RealtimePilotOutcome:
    if trace.trace_kind != "episode" or trace.brain_mode != "realtime":
        raise ValueError("only Realtime episode traces can become pilot outcomes")
    if trace.transport != "server_ws":
        raise ValueError("Phase 2 pilot outcomes require server WebSocket transport")
    arm_mapping = {"control_full": "full", "mini": "mini"}
    arm = arm_mapping.get(trace.experiment_arm)
    if arm is None:
        raise ValueError(
            "Realtime pilot trace must be assigned to control_full or mini"
        )
    if trace.estimated_cost_usd is None:
        raise ValueError("Realtime episode trace is missing versioned cost attribution")
    tool_calls = _required_int(trace, "tool_calls")
    valid_tool_calls = _required_int(trace, "valid_tool_calls")
    semantic_tool_calls = _required_int(trace, "semantic_tool_calls")
    success_source = trace.success_source
    return RealtimePilotOutcome(
        outcome_id=trace.event_id,
        observed_at=datetime.fromtimestamp(trace.timestamp, tz=timezone.utc),
        session_id_hash=trace.session_id_hash,
        rollout_id=trace.rollout_id,
        rollout_stage=trace.rollout_stage,
        experiment_id=trace.experiment_id,
        experiment_stage=trace.experiment_stage,
        candidate_experiment_arm=trace.candidate_experiment_arm,
        arm=arm,
        transport="server_ws",
        provider=trace.provider,
        model=trace.model,
        protocol_version=trace.protocol_version,
        prompt_version=trace.prompt_version,
        reasoning_effort=trace.reasoning_or_thinking_level,
        voice=trace.voice,
        age_band=trace.age_band,
        word_type=trace.word_type,
        attempt_bucket=trace.attempt_bucket,
        connection_success=_required_bool(trace, "connection_success"),
        session_configuration_success=_required_bool(
            trace,
            "session_configuration_success",
        ),
        episode_completed=_required_bool(trace, "episode_completed"),
        end_reason=trace.end_reason,
        first_audio_ms=trace.first_audio_ms,
        interruption_stop_ms=trace.interruption_stop_ms,
        tool_calls=tool_calls,
        valid_tool_calls=valid_tool_calls,
        semantic_tool_calls=semantic_tool_calls,
        duplicate_tool_calls=_required_int(trace, "duplicate_tool_calls"),
        orphan_tasks=_required_int(trace, "orphan_tasks"),
        stuck_playback=_required_bool(trace, "stuck_playback"),
        fallback_used=bool(trace.fallback_used),
        provider_error=trace.error_category in _PROVIDER_ERROR_CATEGORIES,
        premature_word_supply=bool(trace.premature_word_supply),
        recovery_observed=success_source == "local_asr",
        success_source=success_source,
        model_only_word_advance=bool(
            trace.word_advanced
            and success_source in {"realtime_transcript", "tutor_tool"}
        ),
        estimated_cost_usd=trace.estimated_cost_usd,
        critical_safety_or_privacy_incident=(trace.critical_safety_or_privacy_incident),
    )


def convert_realtime_pilot_outcomes(
    traces: list[ModelTrace],
) -> list[RealtimePilotOutcome]:
    outcomes: list[RealtimePilotOutcome] = []
    seen: set[str] = set()
    for trace in traces:
        if trace.trace_kind != "episode" or trace.brain_mode != "realtime":
            continue
        outcome = realtime_pilot_outcome_from_trace(trace)
        if outcome.outcome_id in seen:
            raise ValueError(
                f"duplicate Realtime episode event_id: {outcome.outcome_id}"
            )
        seen.add(outcome.outcome_id)
        outcomes.append(outcome)
    return outcomes


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace-export", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    outcomes = convert_realtime_pilot_outcomes(
        load_model_trace_export(args.trace_export)
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as handle:
        for outcome in outcomes:
            handle.write(outcome.model_dump_json() + "\n")


if __name__ == "__main__":
    main()
