"""Convert content-free Regular outcome traces into Phase 4 live-analysis records."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path

from app.model_telemetry import ModelTrace

from .schemas import RegularLiveOutcome

_PROVIDER_ERROR_CATEGORIES = {
    "authentication",
    "network",
    "provider_not_configured",
    "provider_request",
    "provider_server",
    "provider_unknown",
    "circuit_open",
    "identifier_bounds",
    "invalid_schema",
    "model_access",
    "other_4xx",
    "unsupported_parameter",
    "rate_limit",
    "safety_or_empty_output",
    "timeout",
}


def _required_metric(trace: ModelTrace, field_name: str) -> float:
    value = getattr(trace, field_name)
    if value is None:
        raise ValueError(f"Regular outcome trace is missing {field_name}")
    return float(value)


def regular_live_outcome_from_trace(trace: ModelTrace) -> RegularLiveOutcome:
    if trace.trace_kind != "outcome" or trace.brain_mode != "regular":
        raise ValueError("only Regular outcome traces can become live outcomes")
    if not trace.parent_event_id:
        raise ValueError(
            "Regular outcome trace is missing its decision parent_event_id"
        )
    if trace.recovery_observed is None:
        raise ValueError("Regular outcome trace is missing recovery_observed")
    if trace.schema_valid is None or trace.semantic_valid is None:
        raise ValueError("Regular outcome trace is missing validity attribution")
    if trace.estimated_cost_usd is None:
        raise ValueError("Regular outcome trace is missing versioned cost attribution")
    if trace.forced_tool_expected and trace.forced_tool_adherent is None:
        raise ValueError("forced-tool outcome is missing adherence attribution")
    return RegularLiveOutcome(
        outcome_id=trace.event_id,
        decision_event_id=trace.parent_event_id,
        observed_at=datetime.fromtimestamp(trace.timestamp, tz=timezone.utc),
        session_id_hash=trace.session_id_hash,
        rollout_id=trace.rollout_id,
        rollout_stage=trace.rollout_stage,
        experiment_id=trace.experiment_id,
        experiment_stage=trace.experiment_stage,
        arm=trace.experiment_arm,
        provider=trace.provider,
        model=trace.model,
        protocol_version=trace.protocol_version,
        prompt_version=trace.prompt_version,
        schema_version=trace.schema_version,
        reasoning_or_thinking_level=trace.reasoning_or_thinking_level,
        age_band=trace.age_band,
        word_type=trace.word_type,
        attempt_bucket=trace.attempt_bucket,
        error_type=trace.error_type,
        policy_version=trace.policy_version,
        policy_path=trace.policy_path,
        policy_reason_code=trace.policy_reason_code,
        controller_selected=trace.controller_selected,
        candidate_set_size=trace.candidate_set_size,
        response_purpose=trace.response_purpose,
        audible_word_count=trace.audible_word_count,
        audible_segment_count=trace.audible_segment_count,
        audible_source=trace.audible_source,
        prompt_character_count=trace.prompt_character_count,
        provider_request_contract_version=(
            trace.provider_request_contract_version
        ),
        provider_sdk_version=trace.provider_sdk_version,
        provider_attempt_count=trace.provider_attempt_count,
        provider_retry_count=trace.provider_retry_count,
        deadline_exhausted=trace.deadline_exhausted,
        queue_wait_ms=trace.queue_wait_ms,
        fallback_ready_ms=trace.fallback_ready_ms,
        recovery_observed=trace.recovery_observed,
        success_source=trace.success_source,
        decision_ms=_required_metric(trace, "decision_ms"),
        delivery_ms=_required_metric(trace, "delivery_ms"),
        total_intervention_ms=_required_metric(trace, "total_intervention_ms"),
        estimated_cost_usd=trace.estimated_cost_usd,
        provider_error=trace.error_category in _PROVIDER_ERROR_CATEGORIES,
        error_category=trace.error_category,
        error_subcode=trace.error_subcode,
        error_status_code=trace.error_status_code,
        error_parameter_name=trace.error_parameter_name,
        error_transient=trace.error_transient,
        fallback_used=bool(trace.fallback_used),
        schema_valid=trace.schema_valid,
        semantic_valid=trace.semantic_valid,
        forced_tool_expected=bool(trace.forced_tool_expected),
        forced_tool_adherent=(
            trace.forced_tool_adherent
            if trace.forced_tool_adherent is not None
            else True
        ),
        premature_word_supply=bool(trace.premature_word_supply),
        repeated_intervention=bool(trace.repeated_intervention),
        invalid_arguments_executed=bool(trace.invalid_arguments_executed),
        incorrect_word_advancement=bool(
            trace.word_advanced and trace.success_source != "local_asr"
        ),
        critical_safety_or_privacy_incident=bool(
            trace.critical_safety_or_privacy_incident
        ),
    )


def convert_regular_live_outcomes(traces: list[ModelTrace]) -> list[RegularLiveOutcome]:
    outcomes: list[RegularLiveOutcome] = []
    seen_outcomes: set[str] = set()
    seen_parents: set[str] = set()
    for trace in traces:
        if trace.trace_kind != "outcome" or trace.brain_mode != "regular":
            continue
        outcome = regular_live_outcome_from_trace(trace)
        if outcome.outcome_id in seen_outcomes:
            raise ValueError(
                f"duplicate Regular outcome event_id: {outcome.outcome_id}"
            )
        if trace.parent_event_id in seen_parents:
            raise ValueError(
                f"multiple Regular outcomes reference decision {trace.parent_event_id}"
            )
        seen_outcomes.add(outcome.outcome_id)
        seen_parents.add(trace.parent_event_id)
        outcomes.append(outcome)
    return outcomes


def load_model_trace_export(path: Path) -> list[ModelTrace]:
    traces: list[ModelTrace] = []
    for line_number, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(),
        start=1,
    ):
        if not line.strip():
            continue
        marker = "MODEL_EVAL "
        if marker in line:
            payload = line.split(marker, 1)[1]
        elif line.lstrip().startswith("{"):
            payload = line.strip()
        else:
            raise ValueError(f"unrecognized trace export line {line_number}")
        try:
            traces.append(ModelTrace.model_validate_json(payload))
        except Exception as exc:
            raise ValueError(f"invalid model trace at line {line_number}") from exc
    return traces


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace-export", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    outcomes = convert_regular_live_outcomes(load_model_trace_export(args.trace_export))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as handle:
        for outcome in outcomes:
            handle.write(outcome.model_dump_json(exclude_none=True) + "\n")


if __name__ == "__main__":
    main()
