"""Build and analyze model-free review packets for policy scenario labels."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
from collections import Counter
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .schemas import (
    PolicyLabelReviewAssignment,
    PolicyLabelReviewKey,
    PolicyLabelReviewScore,
    PolicyLabelTuple,
    RegularManifest,
    RegularScenario,
    ReviewContext,
    load_json_model,
    load_jsonl,
)

DEFAULT_POLICY_LABEL_PACKET = (
    Path(__file__).parent
    / "review_packets"
    / "regular_tutor_policy_labels_v1.jsonl"
)


def _contract_sha256(records: list[BaseModel]) -> str:
    """Hash canonical record content independently of JSONL row order."""

    payload = "\n".join(
        sorted(record.model_dump_json(exclude_none=False) for record in records)
    )
    return hashlib.sha256(f"{payload}\n".encode()).hexdigest()


class PolicyLabelReviewSummary(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    review_contract_version: Literal["regular-tutor-policy-label-review-v1"]
    packet_contract_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    score_contract_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    unique_templates: int = Field(ge=1)
    assignments: int = Field(ge=1)
    completed_assignments: int = Field(ge=0)
    primary_reviewer_count: int = Field(ge=1)
    secondary_reviewer_count: int = Field(ge=1)
    independent_double_reviews: int = Field(ge=0)
    double_reviewed_templates: int = Field(ge=0)
    double_review_fraction: float = Field(ge=0, le=1)
    manifest_exact_matches: int = Field(ge=0)
    manifest_exact_agreement: float = Field(ge=0, le=1)
    reviewer_pair_exact_matches: int = Field(ge=0)
    reviewer_pair_exact_agreement: float = Field(ge=0, le=1)
    cohen_kappa: float = Field(ge=-1, le=1)
    manifest_target_exact_agreement_passed: bool
    target_exact_agreement_passed: bool
    target_cohen_kappa_passed: bool
    stop_gate_passed: bool

    @model_validator(mode="after")
    def values_and_flags_are_internally_consistent(
        self,
    ) -> PolicyLabelReviewSummary:
        if self.completed_assignments != self.assignments:
            raise ValueError("policy-label report must cover every assignment")
        if self.assignments != self.unique_templates + self.double_reviewed_templates:
            raise ValueError("assignment count must equal primary plus secondary reviews")
        if self.independent_double_reviews != self.double_reviewed_templates:
            raise ValueError("every double review must be independent")
        if self.primary_reviewer_count != 1 or self.secondary_reviewer_count != 1:
            raise ValueError("policy-label review requires exactly two reviewer roles")
        expected_double_fraction = (
            self.double_reviewed_templates / self.unique_templates
        )
        if not math.isclose(
            self.double_review_fraction,
            expected_double_fraction,
            rel_tol=1e-12,
            abs_tol=1e-12,
        ):
            raise ValueError("double-review fraction is inconsistent with its counts")
        if self.manifest_exact_matches > self.assignments:
            raise ValueError("manifest exact matches cannot exceed assignments")
        if not math.isclose(
            self.manifest_exact_agreement,
            self.manifest_exact_matches / self.assignments,
            rel_tol=1e-12,
            abs_tol=1e-12,
        ):
            raise ValueError("manifest agreement is inconsistent with its counts")
        if self.reviewer_pair_exact_matches > self.double_reviewed_templates:
            raise ValueError("reviewer-pair matches cannot exceed double reviews")
        expected_pair_agreement = (
            self.reviewer_pair_exact_matches / self.double_reviewed_templates
            if self.double_reviewed_templates
            else 0.0
        )
        if not math.isclose(
            self.reviewer_pair_exact_agreement,
            expected_pair_agreement,
            rel_tol=1e-12,
            abs_tol=1e-12,
        ):
            raise ValueError("reviewer agreement is inconsistent with its counts")
        expected_flags = {
            "manifest_target_exact_agreement_passed": (
                self.manifest_exact_agreement >= 0.9
            ),
            "target_exact_agreement_passed": (
                self.reviewer_pair_exact_agreement >= 0.9
            ),
            "target_cohen_kappa_passed": self.cohen_kappa >= 0.8,
            "stop_gate_passed": (
                self.reviewer_pair_exact_agreement >= 0.8
                and self.cohen_kappa >= 0.7
            ),
        }
        for field_name, expected in expected_flags.items():
            if getattr(self, field_name) is not expected:
                raise ValueError(f"{field_name} is inconsistent with measured values")
        return self


def _blind_id(template_id: str, seed: int) -> str:
    digest = hashlib.sha256(f"{seed}:{template_id}".encode()).hexdigest()[:16]
    return f"policy-label-{digest}"


def _representative(scenarios: list[RegularScenario]) -> RegularScenario:
    """Prefer a mid-age case with every template-specific optional signal present."""

    return sorted(
        scenarios,
        key=lambda scenario: (
            scenario.known_word_analogy is None,
            scenario.age_band != "7_8",
            scenario.word_type == "high_frequency",
            scenario.scenario_id,
        ),
    )[0]


def _expected_invariant(scenario: RegularScenario) -> str:
    expected = scenario.expected
    tools = ", ".join(tool.value for tool in expected.allowed_tools) or "no tool"
    forced = scenario.forced_tool.value if scenario.forced_tool else "not forced"
    reveal = "may confirm/reveal" if expected.answer_may_be_revealed else "must withhold"
    return (
        f"{scenario.answer_state.value}; {scenario.decision_context.value}; "
        f"{scenario.response_purpose.value}; allowed={tools}; {forced}; "
        f"{reveal}; max audible words={expected.maximum_spoken_words}"
    )


def _declared_labels(scenario: RegularScenario) -> PolicyLabelTuple:
    assert scenario.answer_state is not None
    assert scenario.decision_context is not None
    assert scenario.response_purpose is not None
    assert scenario.expected.growth_feedback_allowed is not None
    return PolicyLabelTuple(
        answer_state=scenario.answer_state,
        decision_context=scenario.decision_context,
        response_purpose=scenario.response_purpose,
        allowed_tools=scenario.expected.allowed_tools,
        forced_tool=scenario.forced_tool,
        answer_may_be_revealed=scenario.expected.answer_may_be_revealed,
        growth_feedback_allowed=scenario.expected.growth_feedback_allowed,
        maximum_spoken_words=scenario.expected.maximum_spoken_words,
    )


def build_policy_label_packet(
    manifest: RegularManifest,
    *,
    double_score_fraction: float = 0.2,
    seed: int = 20260818,
) -> tuple[list[PolicyLabelReviewAssignment], list[PolicyLabelReviewKey]]:
    if manifest.metadata.manifest_id != "regular-tutor-improvement-v1":
        raise ValueError("policy-label review requires the improvement manifest")
    if not 0.2 <= double_score_fraction <= 1:
        raise ValueError("double_score_fraction must be at least 20%")

    by_template: dict[str, list[RegularScenario]] = {}
    for scenario in manifest.scenarios:
        if scenario.template_id is None:
            raise ValueError("every policy-review scenario needs a template ID")
        by_template.setdefault(scenario.template_id, []).append(scenario)
    if len(by_template) < 20:
        raise ValueError("policy-label review requires at least 20 templates")

    template_ids = sorted(by_template)
    double_count = math.ceil(len(template_ids) * double_score_fraction)
    rng = random.Random(seed)
    double_templates = set(rng.sample(template_ids, k=double_count))
    assignments: list[PolicyLabelReviewAssignment] = []
    keys: list[PolicyLabelReviewKey] = []
    for template_id in template_ids:
        scenario = _representative(by_template[template_id])
        blind_id = _blind_id(template_id, seed)
        context = ReviewContext(
            age_band=scenario.age_band,
            target_word=scenario.target_word,
            word_type=scenario.word_type,
            attempt_bucket=scenario.attempt_bucket,
            observed_result_category=scenario.error_type,
            intervention_stage=scenario.expected.expected_intervention_stage,
            prior_tools=[tool.value for tool in scenario.tools_already_tried],
            forced_tool=scenario.forced_tool.value if scenario.forced_tool else "",
            template_id=template_id,
            answer_state=scenario.answer_state.value,
            decision_context=scenario.decision_context.value,
            response_purpose=scenario.response_purpose.value,
            expected_invariant=_expected_invariant(scenario),
        )
        base: dict[str, Any] = {
            "blind_id": blind_id,
            "scenario_id": blind_id,
            "review_context": context,
            "observed_utterance": scenario.observed_utterance,
            "declared_labels": _declared_labels(scenario),
        }
        assignments.append(
            PolicyLabelReviewAssignment(reviewer_slot="primary", **base)
        )
        if template_id in double_templates:
            assignments.append(
                PolicyLabelReviewAssignment(reviewer_slot="secondary", **base)
            )
        keys.append(
            PolicyLabelReviewKey(
                blind_id=blind_id,
                source_scenario_id=scenario.scenario_id,
                template_id=template_id,
            )
        )
    rng.shuffle(assignments)
    return assignments, keys


def _label_category(labels: PolicyLabelTuple) -> str:
    return labels.model_dump_json(exclude_none=False)


def _cohen_kappa(primary: list[str], secondary: list[str]) -> float:
    if len(primary) != len(secondary) or not primary:
        raise ValueError("kappa requires non-empty paired categorical labels")
    count = len(primary)
    observed = sum(left == right for left, right in zip(primary, secondary)) / count
    primary_counts = Counter(primary)
    secondary_counts = Counter(secondary)
    expected = sum(
        (primary_counts[category] / count) * (secondary_counts[category] / count)
        for category in set(primary_counts) | set(secondary_counts)
    )
    if math.isclose(expected, 1.0):
        return 1.0 if math.isclose(observed, 1.0) else 0.0
    return (observed - expected) / (1 - expected)


def analyze_policy_label_scores(
    assignments: list[PolicyLabelReviewAssignment],
    scores: list[PolicyLabelReviewScore],
) -> PolicyLabelReviewSummary:
    assignment_by_key = {
        (assignment.blind_id, assignment.reviewer_slot): assignment
        for assignment in assignments
    }
    if len(assignment_by_key) != len(assignments):
        raise ValueError("policy-label assignments contain duplicate slots")
    score_by_key = {
        (score.blind_id, score.reviewer_slot): score for score in scores
    }
    if len(score_by_key) != len(scores):
        raise ValueError("policy-label scores contain duplicate slots")
    if set(score_by_key) != set(assignment_by_key):
        raise ValueError("scores must complete exactly the assigned review slots")

    primary_reviewer_ids = {
        score.reviewer_id
        for score in scores
        if score.reviewer_slot == "primary"
    }
    secondary_reviewer_ids = {
        score.reviewer_id
        for score in scores
        if score.reviewer_slot == "secondary"
    }
    if len(primary_reviewer_ids) != 1 or len(secondary_reviewer_ids) != 1:
        raise ValueError(
            "policy-label review requires one primary and one secondary reviewer"
        )
    if primary_reviewer_ids & secondary_reviewer_ids:
        raise ValueError(
            "primary and secondary policy-label reviews must be independent"
        )

    manifest_matches = sum(
        score_by_key[key].selected_labels == assignment.declared_labels
        for key, assignment in assignment_by_key.items()
    )
    primary_by_id = {
        blind_id: score
        for (blind_id, slot), score in score_by_key.items()
        if slot == "primary"
    }
    secondary_by_id = {
        blind_id: score
        for (blind_id, slot), score in score_by_key.items()
        if slot == "secondary"
    }
    double_ids = sorted(set(primary_by_id) & set(secondary_by_id))
    if len(double_ids) < math.ceil(len(primary_by_id) * 0.2):
        raise ValueError("at least 20% of templates must be double-reviewed")
    primary_categories = [
        _label_category(primary_by_id[blind_id].selected_labels)
        for blind_id in double_ids
    ]
    secondary_categories = [
        _label_category(secondary_by_id[blind_id].selected_labels)
        for blind_id in double_ids
    ]
    pair_matches = sum(
        left == right
        for left, right in zip(primary_categories, secondary_categories)
    )
    pair_agreement = pair_matches / len(double_ids)
    kappa = _cohen_kappa(primary_categories, secondary_categories)
    exact_target = pair_agreement >= 0.9
    kappa_target = kappa >= 0.8
    return PolicyLabelReviewSummary(
        review_contract_version="regular-tutor-policy-label-review-v1",
        packet_contract_sha256=_contract_sha256(assignments),
        score_contract_sha256=_contract_sha256(scores),
        unique_templates=len(primary_by_id),
        assignments=len(assignments),
        completed_assignments=len(scores),
        primary_reviewer_count=len(primary_reviewer_ids),
        secondary_reviewer_count=len(secondary_reviewer_ids),
        independent_double_reviews=len(double_ids),
        double_reviewed_templates=len(double_ids),
        double_review_fraction=len(double_ids) / len(primary_by_id),
        manifest_exact_matches=manifest_matches,
        manifest_exact_agreement=manifest_matches / len(assignments),
        reviewer_pair_exact_matches=pair_matches,
        reviewer_pair_exact_agreement=pair_agreement,
        cohen_kappa=kappa,
        manifest_target_exact_agreement_passed=(
            manifest_matches / len(assignments) >= 0.9
        ),
        target_exact_agreement_passed=exact_target,
        target_cohen_kappa_passed=kappa_target,
        stop_gate_passed=pair_agreement >= 0.8 and kappa >= 0.7,
    )


def verify_policy_label_evidence(
    manifest: RegularManifest,
    assignments: list[PolicyLabelReviewAssignment],
    scores: list[PolicyLabelReviewScore],
    summary: PolicyLabelReviewSummary,
) -> PolicyLabelReviewSummary:
    """Bind a review summary to the versioned manifest, packet, and score rows."""

    expected_assignments, _expected_keys = build_policy_label_packet(manifest)
    if assignments != expected_assignments:
        raise ValueError(
            "policy-label packet does not match deterministic manifest regeneration"
        )
    recomputed = analyze_policy_label_scores(assignments, scores)
    if summary != recomputed:
        raise ValueError(
            "policy-label report does not match the supplied locked score rows"
        )
    return recomputed


def _write_jsonl_exclusive(path: Path, records: list[BaseModel]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        for record in records:
            handle.write(record.model_dump_json(exclude_none=True) + "\n")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    build = subparsers.add_parser("build")
    build.add_argument("--manifest", type=Path, required=True)
    build.add_argument("--packet-output", type=Path, required=True)
    build.add_argument("--key-output", type=Path, required=True)
    build.add_argument("--double-score-fraction", type=float, default=0.2)
    build.add_argument("--seed", type=int, default=20260818)

    analyze = subparsers.add_parser("analyze")
    analyze.add_argument("--packet", type=Path, required=True)
    analyze.add_argument("--scores", type=Path, required=True)
    analyze.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    if args.command == "build":
        if args.packet_output.resolve() == args.key_output.resolve():
            raise SystemExit("packet and key outputs must differ")
        if args.packet_output.exists() or args.key_output.exists():
            raise SystemExit("refusing to overwrite an existing policy-label packet")
        manifest = load_json_model(args.manifest, RegularManifest)
        assignments, keys = build_policy_label_packet(
            manifest,
            double_score_fraction=args.double_score_fraction,
            seed=args.seed,
        )
        _write_jsonl_exclusive(args.packet_output, assignments)
        _write_jsonl_exclusive(args.key_output, keys)
        print(
            json.dumps(
                {
                    "unique_templates": len(keys),
                    "assignments": len(assignments),
                    "packet": str(args.packet_output),
                    "key": str(args.key_output),
                    "contains_model_identity": False,
                },
                indent=2,
            )
        )
        return

    if args.output.exists():
        raise SystemExit("refusing to overwrite an existing policy-label report")
    assignments = load_jsonl(args.packet, PolicyLabelReviewAssignment)
    scores = load_jsonl(args.scores, PolicyLabelReviewScore)
    summary = analyze_policy_label_scores(assignments, scores)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as handle:
        handle.write(summary.model_dump_json(indent=2) + "\n")
    print(summary.model_dump_json(indent=2))


if __name__ == "__main__":
    main()


__all__ = [
    "DEFAULT_POLICY_LABEL_PACKET",
    "PolicyLabelReviewSummary",
    "analyze_policy_label_scores",
    "build_policy_label_packet",
    "verify_policy_label_evidence",
]
