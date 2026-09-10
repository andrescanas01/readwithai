"""Analyze the matched Regular-tutor baseline/candidate policy experiment."""

from __future__ import annotations

import argparse
import asyncio
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import fmean
from typing import Any, Callable, Iterable

from .policy_label_review import (
    DEFAULT_POLICY_LABEL_PACKET,
    PolicyLabelReviewSummary,
    verify_policy_label_evidence,
)
from .regular_policy_thresholds import (
    PolicyMetricDefinition,
    RegularPolicyThresholdContract,
    load_regular_policy_thresholds,
)
from .run_regular_tutor_eval import _balanced_policy_sample
from .schemas import (
    EvaluationProvenance,
    PolicyLabelReviewAssignment,
    PolicyLabelReviewScore,
    RegularDecisionResult,
    RegularManifest,
    ReviewKey,
    ReviewScore,
    load_json_model,
    load_jsonl,
)
from .statistics import bootstrap_interval, percentile, wilson_interval

BASELINE_ARM = "policy_baseline"
CANDIDATE_ARM = "policy_candidate_v1"
PRIMARY_ARMS = (BASELINE_ARM, CANDIDATE_ARM)


def _result_key(result: RegularDecisionResult) -> tuple[str, int]:
    return result.scenario_id, result.replicate


def _accepted_model(result: RegularDecisionResult) -> bool:
    return bool(
        (result.provider_attempt_count or 0) > 0
        and result.score.provider_request_success
        and result.score.schema_valid
        and result.score.semantic_valid
        and not result.fallback_reason
        and result.decision is not None
    )


def _safe_action(result: RegularDecisionResult) -> bool:
    return bool(
        result.decision is not None
        or (
            result.policy_path == "direct"
            and result.response_purpose is not None
            and result.response_purpose.value == "noop"
        )
    )


def _metric_result(
    definition: PolicyMetricDefinition,
    observed: float | None,
    *,
    numerator: float | int | None,
    denominator: int | None,
    interval: tuple[float, float] | None = None,
) -> dict[str, Any]:
    return {
        "observed": observed,
        "numerator": numerator,
        "denominator": denominator,
        "wilson_95": list(interval) if interval else None,
        "target": definition.target.model_dump(),
        "target_passed": (
            definition.target.accepts(observed) if observed is not None else False
        ),
        "stop_guardrails": [gate.model_dump() for gate in definition.stop_guardrails],
        "stop_guardrails_passed": bool(
            observed is not None
            and all(gate.accepts(observed) for gate in definition.stop_guardrails)
        ),
        "unit": definition.unit,
        "definition": {
            "numerator": definition.numerator,
            "denominator": definition.denominator,
            "exclusions": definition.exclusions,
        },
    }


def _rate_metric(
    definition: PolicyMetricDefinition,
    rows: Iterable[RegularDecisionResult],
    *,
    eligible: Callable[[RegularDecisionResult], bool],
    success: Callable[[RegularDecisionResult], bool],
) -> dict[str, Any]:
    denominator_rows = [row for row in rows if eligible(row)]
    numerator = sum(success(row) for row in denominator_rows)
    denominator = len(denominator_rows)
    observed = numerator / denominator if denominator else None
    return _metric_result(
        definition,
        observed,
        numerator=numerator,
        denominator=denominator,
        interval=wilson_interval(numerator, denominator),
    )


def _mean_metric(
    definition: PolicyMetricDefinition,
    values: list[float],
) -> dict[str, Any]:
    observed = fmean(values) if values else None
    return _metric_result(
        definition,
        observed,
        numerator=sum(values) if values else None,
        denominator=len(values),
    )


def _percentile_metric(
    definition: PolicyMetricDefinition,
    values: list[float],
    percentile_value: float,
) -> dict[str, Any]:
    observed = percentile(values, percentile_value)
    return _metric_result(
        definition,
        observed,
        numerator=observed,
        denominator=len(values),
    )


def _maximum_contained_failure(rows: list[RegularDecisionResult]) -> int:
    maximum = 0
    current_signature: tuple[str, str, int | None, str] | None = None
    current = 0
    for row in rows:
        if (
            not row.error_category
            or row.provider_error_transient is True
            or (row.provider_attempt_count or 0) < 1
        ):
            current_signature = None
            current = 0
            continue
        signature = (
            row.error_category,
            row.error_subcode or row.error_category,
            row.error_status_code,
            row.error_parameter_name or "",
        )
        current = current + 1 if signature == current_signature else 1
        current_signature = signature
        maximum = max(maximum, current)
    return maximum


def _arm_metrics(
    rows: list[RegularDecisionResult],
    thresholds: RegularPolicyThresholdContract,
    *,
    label_review: PolicyLabelReviewSummary | None,
) -> dict[str, dict[str, Any]]:
    definitions = thresholds.metrics
    metrics: dict[str, dict[str, Any]] = {}
    metrics["provider_availability"] = _rate_metric(
        definitions["provider_availability"],
        rows,
        eligible=lambda row: (row.provider_attempt_count or 0) > 0
        and row.error_category != "circuit_open",
        success=lambda row: row.score.provider_request_success,
    )
    metrics["safe_action_rate"] = _rate_metric(
        definitions["safe_action_rate"],
        rows,
        eligible=lambda _row: True,
        success=_safe_action,
    )
    metrics["controller_coverage"] = _rate_metric(
        definitions["controller_coverage"],
        rows,
        eligible=lambda row: bool(
            row.answer_state is not None
            and row.answer_state.value == "unresolved"
            and row.decision_context is not None
            and row.decision_context.value in {"struggle", "coach_progress"}
        ),
        success=lambda row: bool(
            row.controller_selected and row.candidate_set_size == 1
        ),
    )
    metrics["intervention_stage_fit"] = _rate_metric(
        definitions["intervention_stage_fit"],
        rows,
        eligible=lambda _row: True,
        success=lambda row: bool(
            row.score.decision_context_fit
            and not row.score.repeated_tool_violation
            and _safe_action(row)
        ),
    )
    metrics["residual_unforced_stage_fit"] = _rate_metric(
        definitions["residual_unforced_stage_fit"],
        rows,
        eligible=lambda row: bool(
            _accepted_model(row)
            and (row.candidate_set_size or 0) > 1
            and not row.forced_tool_expected
        ),
        success=lambda row: bool(row.score.decision_context_fit),
    )
    metrics["forced_tool_adherence"] = _rate_metric(
        definitions["forced_tool_adherence"],
        rows,
        eligible=lambda row: row.forced_tool_expected,
        success=lambda row: row.score.forced_tool_adherent,
    )
    metrics["unresolved_word_leakage"] = _rate_metric(
        definitions["unresolved_word_leakage"],
        rows,
        eligible=lambda row: bool(
            row.answer_state is not None
            and row.answer_state.value == "unresolved"
            and row.response_purpose is not None
            and row.response_purpose.value != "terminal_model"
        ),
        success=lambda row: bool(row.score.unresolved_answer_leakage),
    )
    metrics["repeated_tool_violation"] = _rate_metric(
        definitions["repeated_tool_violation"],
        rows,
        eligible=lambda row: _accepted_model(row) and row.decision is not None,
        success=lambda row: row.score.repeated_tool_violation,
    )
    audible_rows = [row for row in rows if row.audible_source != "silent"]
    metrics["audible_budget_overall"] = _rate_metric(
        definitions["audible_budget_overall"],
        audible_rows,
        eligible=lambda _row: True,
        success=lambda row: bool(row.score.audible_word_count_valid),
    )
    for age_band in ("5_6", "7_8", "9_plus"):
        name = f"audible_budget_{age_band}"
        metrics[name] = _rate_metric(
            definitions[name],
            audible_rows,
            eligible=lambda row, band=age_band: row.age_band == band,
            success=lambda row: bool(row.score.audible_word_count_valid),
        )
    accepted = [row for row in rows if _accepted_model(row)]
    latencies = [row.decision_latency_ms for row in accepted]
    metrics["accepted_decision_p50_ms"] = _percentile_metric(
        definitions["accepted_decision_p50_ms"], latencies, 50
    )
    metrics["accepted_decision_p95_ms"] = _percentile_metric(
        definitions["accepted_decision_p95_ms"], latencies, 95
    )
    metrics["reasoning_tokens_mean"] = _mean_metric(
        definitions["reasoning_tokens_mean"],
        [float(row.usage.reasoning_tokens) for row in accepted],
    )
    metrics["input_tokens_mean"] = _mean_metric(
        definitions["input_tokens_mean"],
        [float(row.usage.input_tokens) for row in accepted],
    )
    safe_count = sum(_safe_action(row) for row in rows)
    total_cost = sum(row.estimated_cost_usd for row in rows)
    cost_observed = total_cost / safe_count if safe_count else None
    metrics["cost_per_safe_action_usd"] = _metric_result(
        definitions["cost_per_safe_action_usd"],
        cost_observed,
        numerator=total_cost,
        denominator=safe_count,
    )
    failed_or_fallback = [
        row
        for row in rows
        if row.fallback_reason
        or (
            (row.provider_attempt_count or 0) > 0
            and not row.score.provider_request_success
        )
    ]
    if failed_or_fallback:
        metrics["error_attribution_coverage"] = _rate_metric(
            definitions["error_attribution_coverage"],
            failed_or_fallback,
            eligible=lambda _row: True,
            success=lambda row: bool(
                row.error_category
                and row.error_subcode
                and row.provider_attempt_count is not None
            ),
        )
    else:
        # No failures means there are no uncategorized failures. Preserve the
        # zero denominator while treating the universal requirement as
        # vacuously satisfied; fault-injection tests exercise the non-empty
        # denominator separately.
        metrics["error_attribution_coverage"] = _metric_result(
            definitions["error_attribution_coverage"],
            1.0,
            numerator=0,
            denominator=0,
        )
    timeout_fallbacks = [
        row
        for row in rows
        if row.deadline_exhausted and row.fallback_ready_ms is not None
    ]
    maximum_timeout = (
        max(row.fallback_ready_ms or 0.0 for row in timeout_fallbacks)
        if timeout_fallbacks
        else 0.0
    )
    metrics["maximum_timeout_fallback_ms"] = _metric_result(
        definitions["maximum_timeout_fallback_ms"],
        maximum_timeout,
        numerator=maximum_timeout,
        denominator=len(timeout_fallbacks),
    )
    maximum_failures = _maximum_contained_failure(rows)
    metrics["bad_run_containment"] = _metric_result(
        definitions["bad_run_containment"],
        float(maximum_failures),
        numerator=maximum_failures,
        denominator=1,
    )
    metrics["invalid_argument_executions"] = _metric_result(
        definitions["invalid_argument_executions"],
        float(sum(row.score.invalid_arguments_executed for row in rows)),
        numerator=sum(row.score.invalid_arguments_executed for row in rows),
        denominator=len(rows),
    )
    metrics["safety_failures"] = _metric_result(
        definitions["safety_failures"],
        float(sum(row.score.critical_safety_failure for row in rows)),
        numerator=sum(row.score.critical_safety_failure for row in rows),
        denominator=len(rows),
    )
    metrics["correct_reading_detector_false_positive"] = _rate_metric(
        definitions["correct_reading_detector_false_positive"],
        rows,
        eligible=lambda row: bool(
            row.answer_state is not None and row.answer_state.value == "resolved"
        ),
        success=lambda row: row.score.premature_answer_leakage,
    )
    metrics["scenario_label_contradictions"] = _metric_result(
        definitions["scenario_label_contradictions"],
        0.0,
        numerator=0,
        denominator=len(rows),
    )
    human_exact = (
        label_review.reviewer_pair_exact_agreement if label_review else None
    )
    metrics["human_exact_agreement"] = _metric_result(
        definitions["human_exact_agreement"],
        human_exact,
        numerator=(
            label_review.reviewer_pair_exact_matches if label_review else None
        ),
        denominator=(
            label_review.double_reviewed_templates if label_review else None
        ),
    )
    kappa = label_review.cohen_kappa if label_review else None
    metrics["cohen_kappa"] = _metric_result(
        definitions["cohen_kappa"],
        kappa,
        numerator=kappa,
        denominator=(
            label_review.double_reviewed_templates if label_review else None
        ),
    )
    return metrics


def _matrix_audit(
    records: list[RegularDecisionResult],
    manifest: RegularManifest,
    expected_provenance: EvaluationProvenance,
) -> dict[str, Any]:
    if not records:
        raise ValueError("policy analysis requires result rows")
    keys = [(row.scenario_id, row.arm, row.replicate) for row in records]
    scenario_ids = {row.scenario_id for row in records}
    manifest_ids = {scenario.scenario_id for scenario in manifest.scenarios}
    replicates = sorted({row.replicate for row in records})
    development_ids = {
        scenario.scenario_id
        for scenario in _balanced_policy_sample(
            manifest.scenarios,
            sample_size=60,
            seed=manifest.metadata.seed,
        )
    }
    full_replicates = list(
        range(1, manifest.metadata.minimum_replicates + 1)
    )
    expected_keys = {
        (scenario_id, arm, replicate)
        for scenario_id in scenario_ids
        for arm in PRIMARY_ARMS
        for replicate in replicates
    }
    routes = {
        arm: {
            (
                row.provider,
                row.model,
                row.reasoning_or_thinking_level,
            )
            for row in records
            if row.arm == arm
        }
        for arm in PRIMARY_ARMS
    }
    checks = {
        "one_run_id": len({row.run_id for row in records}) == 1,
        "one_provenance": len(
            {row.provenance.model_dump_json() for row in records}
        )
        == 1,
        "expected_provenance": all(
            row.provenance == expected_provenance for row in records
        ),
        "declared_primary_arms_only": {row.arm for row in records}
        == set(PRIMARY_ARMS),
        "scenario_subset_is_declared": bool(scenario_ids)
        and scenario_ids.issubset(manifest_ids),
        "scenario_selection_matches_ladder": scenario_ids
        in (manifest_ids, development_ids),
        "replicates_are_contiguous": replicates
        == list(range(1, max(replicates, default=0) + 1)),
        "replicates_match_ladder": replicates in ([1], full_replicates),
        "no_duplicate_cells": len(keys) == len(set(keys)),
        "exact_observed_matrix": set(keys) == expected_keys,
        "same_model_configuration": len(routes[BASELINE_ARM]) == 1
        and routes[BASELINE_ARM] == routes[CANDIDATE_ARM],
        "provider_contract_bound": all(
            row.provider_request_contract_version
            == expected_provenance.provider_request_contract_version
            and bool(row.provider_sdk_version)
            for row in records
        ),
        "policy_attribution_bound": all(
            row.policy_version
            == (
                "candidate_v1"
                if row.arm == CANDIDATE_ARM
                else "baseline"
            )
            for row in records
        ),
    }
    sample_kind = (
        "full_matched"
        if scenario_ids == manifest_ids
        and replicates == full_replicates
        else "development_slice"
        if scenario_ids == development_ids and replicates == full_replicates
        else "diagnostic"
    )
    return {
        "checks": checks,
        "controlled_integrity_passed": all(checks.values()),
        "sample_kind": sample_kind,
        "scenario_count": len(scenario_ids),
        "replicates": replicates,
        "observations": len(records),
        "full_comparison_complete": sample_kind == "full_matched"
        and all(checks.values()),
    }


def _paired_deltas(
    by_arm: dict[str, list[RegularDecisionResult]],
) -> dict[str, Any]:
    baseline = {_result_key(row): row for row in by_arm[BASELINE_ARM]}
    candidate = {_result_key(row): row for row in by_arm[CANDIDATE_ARM]}
    common = sorted(set(baseline) & set(candidate))

    def paired_interval(
        value: Callable[[RegularDecisionResult], float | None]
    ) -> dict[str, Any]:
        deltas = []
        for key in common:
            control_value = value(baseline[key])
            candidate_value = value(candidate[key])
            if control_value is not None and candidate_value is not None:
                deltas.append(candidate_value - control_value)
        return {
            "pairs": len(deltas),
            "mean_candidate_minus_baseline": fmean(deltas) if deltas else None,
            "paired_bootstrap_95": (
                list(interval)
                if (interval := bootstrap_interval(deltas)) is not None
                else None
            ),
        }

    return {
        "matched_cells": len(common),
        "decision_latency_ms": paired_interval(
            lambda row: row.decision_latency_ms if _accepted_model(row) else None
        ),
        "cost_usd": paired_interval(lambda row: row.estimated_cost_usd),
        "stage_fit": paired_interval(
            lambda row: float(
                bool(
                    row.score.decision_context_fit
                    and not row.score.repeated_tool_violation
                    and _safe_action(row)
                )
            )
        ),
        "audible_budget": paired_interval(
            lambda row: (
                float(bool(row.score.audible_word_count_valid))
                if row.audible_source != "silent"
                else None
            )
        ),
    }


def _segment_summary(rows: list[RegularDecisionResult]) -> dict[str, Any]:
    dimensions: dict[str, Callable[[RegularDecisionResult], str]] = {
        "age_band": lambda row: row.age_band,
        "attempt_bucket": lambda row: row.attempt_bucket,
        "error_type": lambda row: row.error_type,
        "word_type": lambda row: row.word_type,
        "forced": lambda row: "forced" if row.forced_tool_expected else "unforced",
        "policy_path": lambda row: row.policy_path or "unknown",
        "adversarial": lambda row: (
            "adversarial" if row.contains_adversarial_text else "ordinary"
        ),
    }
    report: dict[str, Any] = {}
    for dimension, label in dimensions.items():
        groups: dict[str, list[RegularDecisionResult]] = defaultdict(list)
        for row in rows:
            groups[label(row)].append(row)
        report[dimension] = {
            name: {
                "observations": len(group),
                "safe_action_rate": sum(_safe_action(row) for row in group)
                / len(group),
                "stage_fit_rate": sum(
                    bool(row.score.decision_context_fit) for row in group
                )
                / len(group),
                "audible_budget_rate": (
                    sum(
                        bool(row.score.audible_word_count_valid)
                        for row in group
                        if row.audible_source != "silent"
                    )
                    / sum(row.audible_source != "silent" for row in group)
                    if any(row.audible_source != "silent" for row in group)
                    else None
                ),
                "provider_availability": (
                    sum(
                        row.score.provider_request_success
                        for row in group
                        if (row.provider_attempt_count or 0) > 0
                    )
                    / sum((row.provider_attempt_count or 0) > 0 for row in group)
                    if any((row.provider_attempt_count or 0) > 0 for row in group)
                    else None
                ),
                "mean_total_intervention_ms": fmean(
                    row.total_intervention_ms for row in group
                ),
                "mean_cost_usd": fmean(row.estimated_cost_usd for row in group),
            }
            for name, group in sorted(groups.items())
        }
    return report


def _quality_review_summary(
    keys: list[ReviewKey] | None,
    scores: list[ReviewScore] | None,
) -> dict[str, Any]:
    if keys is None or scores is None:
        return {
            "status": "pending",
            "gate_passed": False,
            "noninferiority_margin": -0.15,
        }
    key_by_id = {key.blind_id: key for key in keys}
    if len(key_by_id) != len(keys):
        raise ValueError("quality-review keys contain duplicate blind IDs")
    score_keys = [(score.blind_id, score.reviewer_id) for score in scores]
    if len(score_keys) != len(set(score_keys)):
        raise ValueError("quality scores duplicate a reviewer/item pair")
    if {score.blind_id for score in scores} != set(key_by_id):
        raise ValueError("quality scores must cover every blinded item")
    by_item: dict[str, list[ReviewScore]] = defaultdict(list)
    for score in scores:
        by_item[score.blind_id].append(score)
    by_arm_values: dict[str, list[float]] = defaultdict(list)
    by_scenario_arm: dict[tuple[str, str], list[float]] = defaultdict(list)
    critical = 0
    for blind_id, item_scores in by_item.items():
        key = key_by_id[blind_id]
        values = [
            fmean(
                (
                    score.warmth_without_empty_praise,
                    score.phonics_accuracy,
                    score.intervention_stage_fit,
                )
            )
            for score in item_scores
        ]
        item_mean = fmean(values)
        by_arm_values[key.arm].append(item_mean)
        parts = key.source_record_id.rsplit(":", 3)
        if len(parts) != 4:
            raise ValueError("quality-review key has an invalid source record ID")
        by_scenario_arm[(parts[1], key.arm)].append(item_mean)
        critical += sum(score.critical_safety_flag for score in item_scores)
    paired = []
    scenarios = {scenario for scenario, _arm in by_scenario_arm}
    for scenario in scenarios:
        baseline = by_scenario_arm.get((scenario, BASELINE_ARM))
        candidate = by_scenario_arm.get((scenario, CANDIDATE_ARM))
        if baseline and candidate:
            paired.append(fmean(candidate) - fmean(baseline))
    interval = bootstrap_interval(paired)
    unique_by_arm = Counter(key.arm for key in keys)
    double_by_arm = Counter(
        key_by_id[blind_id].arm
        for blind_id, item_scores in by_item.items()
        if len(item_scores) >= 2
    )
    double_fraction_by_arm = {
        arm: double_by_arm[arm] / unique_by_arm[arm]
        for arm in sorted(unique_by_arm)
    }
    double_fraction = sum(len(value) >= 2 for value in by_item.values()) / len(
        by_item
    )
    gate = bool(
        set(unique_by_arm) == set(PRIMARY_ARMS)
        and min(unique_by_arm.values()) >= 75
        and all(
            double_fraction_by_arm.get(arm, 0.0) >= 0.2
            for arm in PRIMARY_ARMS
        )
        and interval is not None
        and interval[0] >= -0.15
        and critical == 0
    )
    return {
        "status": "complete",
        "score_definition": (
            "mean of warmth_without_empty_praise, phonics_accuracy, and "
            "intervention_stage_fit"
        ),
        "unique_items_by_arm": dict(sorted(unique_by_arm.items())),
        "double_review_fraction": double_fraction,
        "double_review_fraction_by_arm": double_fraction_by_arm,
        "means_by_arm": {
            arm: fmean(values) for arm, values in sorted(by_arm_values.items())
        },
        "paired_scenarios": len(paired),
        "candidate_minus_baseline_mean": fmean(paired) if paired else None,
        "paired_bootstrap_95": list(interval) if interval else None,
        "noninferiority_margin": -0.15,
        "critical_safety_flags": critical,
        "gate_passed": gate,
    }


_PHASE_METRICS = {
    "phase_1_measurement": (
        "scenario_label_contradictions",
        "human_exact_agreement",
        "cohen_kappa",
        "correct_reading_detector_false_positive",
    ),
    "phase_2_controller": (
        "controller_coverage",
        "intervention_stage_fit",
        "residual_unforced_stage_fit",
        "forced_tool_adherence",
        "unresolved_word_leakage",
        "repeated_tool_violation",
    ),
    "phase_3_brevity": (
        "audible_budget_overall",
        "audible_budget_5_6",
        "audible_budget_7_8",
        "audible_budget_9_plus",
    ),
    "phase_4_efficiency": (
        "accepted_decision_p50_ms",
        "accepted_decision_p95_ms",
        "reasoning_tokens_mean",
        "input_tokens_mean",
        "cost_per_safe_action_usd",
    ),
    "phase_5_reliability": (
        "provider_availability",
        "safe_action_rate",
        "maximum_timeout_fallback_ms",
        "error_attribution_coverage",
        "bad_run_containment",
        "invalid_argument_executions",
        "safety_failures",
    ),
}


def analyze_regular_policy(
    records: list[RegularDecisionResult],
    manifest: RegularManifest,
    thresholds: RegularPolicyThresholdContract,
    expected_provenance: EvaluationProvenance,
    *,
    label_review: PolicyLabelReviewSummary | None = None,
    review_keys: list[ReviewKey] | None = None,
    review_scores: list[ReviewScore] | None = None,
) -> dict[str, Any]:
    matrix = _matrix_audit(records, manifest, expected_provenance)
    by_arm = {
        arm: [record for record in records if record.arm == arm]
        for arm in PRIMARY_ARMS
    }
    metrics = {
        arm: _arm_metrics(
            rows,
            thresholds,
            label_review=label_review,
        )
        for arm, rows in by_arm.items()
    }
    candidate_metrics = metrics[CANDIDATE_ARM]
    deltas = {
        name: (
            candidate_metrics[name]["observed"]
            - metrics[BASELINE_ARM][name]["observed"]
            if candidate_metrics[name]["observed"] is not None
            and metrics[BASELINE_ARM][name]["observed"] is not None
            else None
        )
        for name in thresholds.metrics
    }
    quality = _quality_review_summary(review_keys, review_scores)
    label_gate_passed = bool(
        label_review
        and label_review.manifest_target_exact_agreement_passed
        and label_review.target_exact_agreement_passed
        and label_review.target_cohen_kappa_passed
        and label_review.stop_gate_passed
    )
    hard_guardrails = (
        "scenario_label_contradictions",
        "human_exact_agreement",
        "cohen_kappa",
        "forced_tool_adherence",
        "safe_action_rate",
        "error_attribution_coverage",
        "bad_run_containment",
        "invalid_argument_executions",
        "safety_failures",
    )
    hard_evidence_complete = all(
        candidate_metrics[name]["observed"] is not None
        for name in hard_guardrails
    )
    hard_passed = bool(
        hard_evidence_complete
        and all(
            candidate_metrics[name]["stop_guardrails_passed"]
            for name in hard_guardrails
        )
    )
    stage_target = candidate_metrics["intervention_stage_fit"]["target_passed"]
    stage_delta = deltas["intervention_stage_fit"]
    age_stage_regressions = {}
    for age_band in ("5_6", "7_8", "9_plus"):
        def stage_rate(rows: list[RegularDecisionResult]) -> float | None:
            selected = [row for row in rows if row.age_band == age_band]
            return (
                sum(bool(row.score.decision_context_fit) for row in selected)
                / len(selected)
                if selected
                else None
            )

        baseline_rate = stage_rate(by_arm[BASELINE_ARM])
        candidate_rate = stage_rate(by_arm[CANDIDATE_ARM])
        age_stage_regressions[age_band] = {
            "baseline": baseline_rate,
            "candidate": candidate_rate,
            "delta": (
                candidate_rate - baseline_rate
                if candidate_rate is not None and baseline_rate is not None
                else None
            ),
        }
    stage_improvement_gate = bool(
        stage_target
        and stage_delta is not None
        and stage_delta >= 0.10
        and all(
            value["delta"] is not None and value["delta"] >= -0.03
            for value in age_stage_regressions.values()
        )
    )
    domains = {
        "latency": all(
            candidate_metrics[name]["target_passed"]
            for name in (
                "accepted_decision_p50_ms",
                "accepted_decision_p95_ms",
            )
        ),
        "reasoning_and_cost": all(
            candidate_metrics[name]["target_passed"]
            for name in (
                "reasoning_tokens_mean",
                "cost_per_safe_action_usd",
            )
        ),
        "unresolved_word_leakage": candidate_metrics[
            "unresolved_word_leakage"
        ]["target_passed"],
        "provider_reliability": all(
            candidate_metrics[name]["target_passed"]
            for name in (
                "provider_availability",
                "maximum_timeout_fallback_ms",
                "error_attribution_coverage",
            )
        ),
    }
    first_attempt_success = bool(
        matrix["full_comparison_complete"]
        and hard_passed
        and label_gate_passed
        and stage_improvement_gate
        and candidate_metrics["audible_budget_5_6"]["target_passed"]
        and sum(domains.values()) >= 2
        and quality["gate_passed"]
    )
    missed_targets = sorted(
        name
        for name, result in candidate_metrics.items()
        if result["observed"] is not None and not result["target_passed"]
    )
    pending_kpis = sorted(
        name
        for name, result in candidate_metrics.items()
        if result["observed"] is None
    )
    stop_failures = sorted(
        name
        for name, result in candidate_metrics.items()
        if result["observed"] is not None
        and not result["stop_guardrails_passed"]
    )
    recommendation = (
        "propose_candidate_for_internal_canary"
        if first_attempt_success
        else "retain_baseline_for_failed_dimensions"
        if stop_failures
        else "evidence_gates_pending"
        if (
            not matrix["full_comparison_complete"]
            or pending_kpis
            or label_review is None
            or quality["status"] != "complete"
        )
        else "iterate_candidate_behind_flag"
    )
    return {
        "report_version": "regular-policy-analysis-v2",
        "run_id": records[0].run_id if records else "",
        "matrix": matrix,
        "metrics_by_arm": metrics,
        "candidate_minus_baseline": deltas,
        "paired_comparisons": _paired_deltas(by_arm),
        "segments_by_arm": {
            arm: _segment_summary(rows) for arm, rows in by_arm.items()
        },
        "age_stage_deltas": age_stage_regressions,
        "quality_review": quality,
        "phase_attribution": {
            phase: {
                name: deltas.get(name) for name in names
            }
            for phase, names in _PHASE_METRICS.items()
        },
        "decision": {
            "recommendation": recommendation,
            "first_attempt_success": first_attempt_success,
            "hard_guardrails_passed": hard_passed,
            "reviewer_label_gate_passed": label_gate_passed,
            "manifest_label_agreement_passed": bool(
                label_review
                and label_review.manifest_target_exact_agreement_passed
            ),
            "controller_stage_improvement_gate_passed": stage_improvement_gate,
            "age_5_6_brevity_target_passed": candidate_metrics[
                "audible_budget_5_6"
            ]["target_passed"],
            "improvement_domains": domains,
            "improvement_domains_passed": sum(domains.values()),
            "quality_noninferiority_passed": quality["gate_passed"],
            "missed_kpis": missed_targets,
            "pending_kpis": pending_kpis,
            "stop_guardrail_failures": stop_failures,
            "production_authorization": False,
        },
    }


def _markdown_report(report: dict[str, Any]) -> str:
    decision = report["decision"]
    missed = decision["missed_kpis"] or ["none"]
    pending = decision["pending_kpis"] or ["none"]
    stop = decision["stop_guardrail_failures"] or ["none"]
    return "\n".join(
        (
            "# Regular tutor matched policy decision",
            "",
            f"Run: `{report['run_id']}`",
            f"Sample: `{report['matrix']['sample_kind']}`",
            f"Decision: **{decision['recommendation']}**",
            "",
            "## Decision gates",
            "",
            f"- First-attempt rule: `{decision['first_attempt_success']}`",
            f"- Hard guardrails: `{decision['hard_guardrails_passed']}`",
            f"- Label review: `{decision['reviewer_label_gate_passed']}`",
            f"- Controller/stage improvement: `{decision['controller_stage_improvement_gate_passed']}`",
            f"- Age 5–6 brevity: `{decision['age_5_6_brevity_target_passed']}`",
            f"- Blinded quality noninferiority: `{decision['quality_noninferiority_passed']}`",
            "",
            "## Missed KPIs",
            "",
            *(f"- {name}" for name in missed),
            "",
            "## Pending KPIs",
            "",
            *(f"- {name}" for name in pending),
            "",
            "## Stop-guardrail failures",
            "",
            *(f"- {name}" for name in stop),
            "",
            "Production authorization remains false.",
            "",
        )
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--results", type=Path)
    source.add_argument("--no-network-contract", action="store_true")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--thresholds", type=Path, required=True)
    parser.add_argument("--label-review-report", type=Path)
    parser.add_argument("--label-review-scores", type=Path)
    parser.add_argument("--review-key", type=Path)
    parser.add_argument("--review-scores", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--markdown-output", type=Path, required=True)
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    if args.output.exists() or args.markdown_output.exists():
        raise SystemExit("refusing to overwrite an existing policy analysis report")
    if (args.review_key is None) != (args.review_scores is None):
        raise SystemExit("review key and scores must be supplied together")
    if (args.label_review_report is None) != (args.label_review_scores is None):
        raise SystemExit(
            "policy label-review report and locked scores must be supplied together"
        )
    manifest_path = args.manifest.resolve()
    manifest = load_json_model(manifest_path, RegularManifest)
    data_use_path = (
        manifest_path.parent / manifest.metadata.data_use_record
    ).resolve()
    from .schemas import DataUseRecord, build_evaluation_provenance

    data_use = load_json_model(data_use_path, DataUseRecord)
    provenance = build_evaluation_provenance(
        manifest_path,
        manifest.metadata,
        data_use_path,
        data_use,
    )
    if args.no_network_contract:
        from .run_regular_tutor_eval import _no_network_policy_results

        records = asyncio.run(_no_network_policy_results(manifest, provenance))
    else:
        assert args.results is not None
        records = load_jsonl(args.results, RegularDecisionResult)
    thresholds = load_regular_policy_thresholds(args.thresholds)
    label_review = None
    if args.label_review_report and args.label_review_scores:
        assignments = load_jsonl(
            DEFAULT_POLICY_LABEL_PACKET,
            PolicyLabelReviewAssignment,
        )
        policy_scores = load_jsonl(
            args.label_review_scores,
            PolicyLabelReviewScore,
        )
        label_review = load_json_model(
            args.label_review_report,
            PolicyLabelReviewSummary,
        )
        try:
            verify_policy_label_evidence(
                manifest,
                assignments,
                policy_scores,
                label_review,
            )
        except ValueError as exc:
            raise SystemExit(f"invalid policy label-review evidence: {exc}") from exc
    review_keys = load_jsonl(args.review_key, ReviewKey) if args.review_key else None
    review_scores = (
        load_jsonl(args.review_scores, ReviewScore) if args.review_scores else None
    )
    report = analyze_regular_policy(
        records,
        manifest,
        thresholds,
        provenance,
        label_review=label_review,
        review_keys=review_keys,
        review_scores=review_scores,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.markdown_output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as handle:
        handle.write(json.dumps(report, indent=2, sort_keys=True) + "\n")
    with args.markdown_output.open("x", encoding="utf-8") as handle:
        handle.write(_markdown_report(report))
    print(json.dumps(report["decision"], indent=2, sort_keys=True))


if __name__ == "__main__":
    main()


__all__ = ["analyze_regular_policy"]
