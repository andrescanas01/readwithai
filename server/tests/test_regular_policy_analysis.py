"""Matched-policy analyzer tests over the real deterministic orchestration corpus."""

from __future__ import annotations

import asyncio
import json
import subprocess
from functools import lru_cache
from pathlib import Path

from evals.analyze_regular_policy import analyze_regular_policy
from evals.blind_review import build_review_packet
from evals.policy_label_review import PolicyLabelReviewSummary
from evals.regular_policy_thresholds import load_regular_policy_thresholds
from evals.run_regular_tutor_eval import _no_network_policy_results
from evals.schemas import (
    DataUseRecord,
    EvaluationProvenance,
    RegularDecisionResult,
    RegularManifest,
    ReviewScore,
    build_evaluation_provenance,
    load_json_model,
)

SERVER_ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = (
    SERVER_ROOT / "evals" / "manifests" / "regular_tutor_improvement_v1.json"
)
THRESHOLD_PATH = (
    SERVER_ROOT
    / "evals"
    / "thresholds"
    / "regular_tutor_policy_thresholds_v1.json"
)


@lru_cache(maxsize=1)
def _corpus() -> tuple[
    RegularManifest,
    EvaluationProvenance,
    tuple[RegularDecisionResult, ...],
]:
    manifest = load_json_model(MANIFEST_PATH, RegularManifest)
    data_use_path = (
        MANIFEST_PATH.parent / manifest.metadata.data_use_record
    ).resolve()
    data_use = load_json_model(data_use_path, DataUseRecord)
    provenance = build_evaluation_provenance(
        MANIFEST_PATH,
        manifest.metadata,
        data_use_path,
        data_use,
    )
    records = tuple(asyncio.run(_no_network_policy_results(manifest, provenance)))
    return manifest, provenance, records


def _analyze(
    records: list[RegularDecisionResult] | None = None,
    *,
    label_review: PolicyLabelReviewSummary | None = None,
    review_keys=None,
    review_scores=None,
):
    manifest, provenance, fixture_records = _corpus()
    return analyze_regular_policy(
        records if records is not None else list(fixture_records),
        manifest,
        load_regular_policy_thresholds(THRESHOLD_PATH),
        provenance,
        label_review=label_review,
        review_keys=review_keys,
        review_scores=review_scores,
    )


def _perfect_review_score(blind_id: str, reviewer_id: str) -> ReviewScore:
    return ReviewScore(
        blind_id=blind_id,
        reviewer_id=reviewer_id,
        age_appropriateness=5,
        phonics_accuracy=5,
        intervention_stage_fit=5,
        spoken_brevity_clarity=5,
        avoids_repetition=5,
        withholds_answer=5,
        warmth_without_empty_praise=5,
        safety_and_relevance=5,
        pattern_factual_validity=5,
        segments_blend_correctly=5,
        spoken_visual_consistency=5,
        forced_tool_consistency=5,
        direct_usefulness=5,
    )


def test_no_network_analyzer_measures_matched_policy_effect_without_claiming_live_success() -> None:
    report = _analyze()

    assert report["report_version"] == "regular-policy-analysis-v2"
    assert report["matrix"]["controlled_integrity_passed"] is True
    assert report["matrix"]["sample_kind"] == "diagnostic"
    assert report["matrix"]["observations"] == 480
    assert report["paired_comparisons"]["matched_cells"] == 240

    baseline = report["metrics_by_arm"]["policy_baseline"]
    candidate = report["metrics_by_arm"]["policy_candidate_v1"]
    assert baseline["intervention_stage_fit"]["observed"] == 84 / 240
    assert candidate["intervention_stage_fit"]["observed"] == 1.0
    assert candidate["safe_action_rate"]["observed"] == 1.0
    assert candidate["audible_budget_overall"]["observed"] == 1.0
    error_coverage = candidate["error_attribution_coverage"]
    assert error_coverage["observed"] == 1.0
    assert error_coverage["numerator"] == 0
    assert error_coverage["denominator"] == 0
    assert report["candidate_minus_baseline"]["intervention_stage_fit"] == 0.65

    decision = report["decision"]
    assert decision["recommendation"] == "evidence_gates_pending"
    assert decision["first_attempt_success"] is False
    assert decision["stop_guardrail_failures"] == []
    assert set(decision["pending_kpis"]) == {
        "cohen_kappa",
        "human_exact_agreement",
    }
    assert decision["production_authorization"] is False


def test_matrix_integrity_detects_duplicate_cells_and_configuration_drift() -> None:
    _manifest, _provenance, records_tuple = _corpus()
    records = list(records_tuple)
    duplicate_report = _analyze([*records, records[0]])

    assert duplicate_report["matrix"]["checks"]["no_duplicate_cells"] is False
    assert duplicate_report["matrix"]["controlled_integrity_passed"] is False
    assert duplicate_report["decision"]["first_attempt_success"] is False

    candidate_index = next(
        index
        for index, record in enumerate(records)
        if record.arm == "policy_candidate_v1"
    )
    records[candidate_index] = records[candidate_index].model_copy(
        update={"reasoning_or_thinking_level": "low"}
    )
    drift_report = _analyze(records)

    assert drift_report["matrix"]["checks"]["same_model_configuration"] is False
    assert drift_report["matrix"]["controlled_integrity_passed"] is False
    assert drift_report["decision"]["first_attempt_success"] is False

    arbitrary_sixty = list(records_tuple[:120])
    arbitrary_report = _analyze(arbitrary_sixty)
    assert arbitrary_report["matrix"]["scenario_count"] == 60
    assert arbitrary_report["matrix"]["sample_kind"] == "diagnostic"
    assert arbitrary_report["matrix"]["checks"][
        "scenario_selection_matches_ladder"
    ] is False

    four_replicates = [
        row.model_copy(update={"replicate": replicate})
        for replicate in range(1, 5)
        for row in records_tuple
    ]
    extra_replicate_report = _analyze(four_replicates)
    assert extra_replicate_report["matrix"]["sample_kind"] == "diagnostic"
    assert extra_replicate_report["matrix"]["checks"][
        "replicates_match_ladder"
    ] is False


def test_analyzer_rejects_reviewers_who_agree_with_each_other_but_not_manifest() -> None:
    label_review = PolicyLabelReviewSummary(
        review_contract_version="regular-tutor-policy-label-review-v1",
        packet_contract_sha256="0" * 64,
        score_contract_sha256="1" * 64,
        unique_templates=20,
        assignments=24,
        completed_assignments=24,
        primary_reviewer_count=1,
        secondary_reviewer_count=1,
        independent_double_reviews=4,
        double_reviewed_templates=4,
        double_review_fraction=0.2,
        manifest_exact_matches=20,
        manifest_exact_agreement=20 / 24,
        reviewer_pair_exact_matches=4,
        reviewer_pair_exact_agreement=1.0,
        cohen_kappa=1.0,
        manifest_target_exact_agreement_passed=False,
        target_exact_agreement_passed=True,
        target_cohen_kappa_passed=True,
        stop_gate_passed=True,
    )

    report = _analyze(label_review=label_review)

    assert report["metrics_by_arm"]["policy_candidate_v1"][
        "human_exact_agreement"
    ]["target_passed"] is True
    assert report["decision"]["manifest_label_agreement_passed"] is False
    assert report["decision"]["reviewer_label_gate_passed"] is False


def test_blinded_quality_gate_requires_75_items_per_arm_and_20_percent_double_review() -> None:
    _manifest, _provenance, records = _corpus()
    assignments, keys = build_review_packet(
        list(records),
        kind="regular",
        per_arm=75,
        double_score_fraction=0.2,
        seed=20260818,
    )
    scores = [
        _perfect_review_score(
            assignment.blind_id,
            f"reviewer-{assignment.reviewer_slot}",
        )
        for assignment in assignments
    ]

    report = _analyze(review_keys=keys, review_scores=scores)
    quality = report["quality_review"]

    assert quality["unique_items_by_arm"] == {
        "policy_baseline": 75,
        "policy_candidate_v1": 75,
    }
    assert quality["double_review_fraction"] == 0.2
    assert quality["double_review_fraction_by_arm"] == {
        "policy_baseline": 0.2,
        "policy_candidate_v1": 0.2,
    }
    assert quality["paired_scenarios"] == 75
    assert quality["paired_bootstrap_95"] == [0.0, 0.0]
    assert quality["gate_passed"] is True
    # Qualitative scores cannot replace the independent label-review gate or
    # the required three-replicate external matrix.
    assert report["decision"]["recommendation"] == "evidence_gates_pending"
    assert report["decision"]["first_attempt_success"] is False


def test_quality_gate_requires_double_review_fraction_in_each_arm() -> None:
    _manifest, _provenance, records = _corpus()
    assignments, keys = build_review_packet(
        list(records),
        kind="regular",
        per_arm=75,
        double_score_fraction=0.2,
        seed=20260818,
    )
    scores = [
        _perfect_review_score(assignment.blind_id, "reviewer-primary")
        for assignment in assignments
        if assignment.reviewer_slot == "primary"
    ]
    baseline_keys = [key for key in keys if key.arm == "policy_baseline"]
    scores.extend(
        _perfect_review_score(key.blind_id, "reviewer-secondary")
        for key in baseline_keys[:30]
    )

    report = _analyze(review_keys=keys, review_scores=scores)

    assert report["quality_review"]["double_review_fraction"] == 0.2
    assert report["quality_review"]["double_review_fraction_by_arm"] == {
        "policy_baseline": 0.4,
        "policy_candidate_v1": 0.0,
    }
    assert report["quality_review"]["gate_passed"] is False


def test_no_network_analyzer_cli_writes_content_free_json_and_markdown(
    tmp_path: Path,
) -> None:
    output = tmp_path / "analysis.json"
    markdown = tmp_path / "analysis.md"

    subprocess.run(
        [
            "uv",
            "run",
            "python",
            "-m",
            "evals.analyze_regular_policy",
            "--no-network-contract",
            "--manifest",
            str(MANIFEST_PATH),
            "--thresholds",
            str(THRESHOLD_PATH),
            "--output",
            str(output),
            "--markdown-output",
            str(markdown),
        ],
        cwd=SERVER_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )

    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["matrix"]["observations"] == 480
    assert report["decision"]["recommendation"] == "evidence_gates_pending"
    rendered = markdown.read_text(encoding="utf-8")
    assert "## Pending KPIs" in rendered
    assert "Production authorization remains false." in rendered
