"""Create browser-safe, blinded policy-label reviewer bundles."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from app.tutor_decision import TutorToolName

from .schemas import (
    PolicyLabelReviewAssignment,
    PolicyLabelReviewKey,
    RegularManifest,
    RegularScenario,
    StrictModel,
    load_json_model,
    load_jsonl,
)

ReviewerSlot = Literal["primary", "secondary"]

REVIEWER_BUNDLE_VERSION = "regular-policy-reviewer-bundle-v1"
REVIEW_RUBRIC_VERSION = "regular-tutor-policy-label-review-v1"
EXPECTED_PRIMARY_ASSIGNMENTS = 20
EXPECTED_SECONDARY_ASSIGNMENTS = 4

EVALS_ROOT = Path(__file__).resolve().parent
DEFAULT_PACKET_PATH = (
    EVALS_ROOT / "review_packets" / "regular_tutor_policy_labels_v1.jsonl"
)
DEFAULT_KEY_PATH = (
    EVALS_ROOT / "review_packets" / "regular_tutor_policy_labels_v1_key.jsonl"
)
DEFAULT_MANIFEST_PATH = (
    EVALS_ROOT / "manifests" / "regular_tutor_improvement_v1.json"
)

_DECISION_TRIGGER_TEXT = {
    "defensive_noop": (
        "A defensive policy check ran after this attempt. The reading flow did not "
        "request a tutor turn."
    ),
    "post_success": (
        "The reading flow requested a brief post-success response after this attempt."
    ),
    "coach_progress": (
        "An active coaching episode detected partial progress and requested its next step."
    ),
    "struggle": (
        "The reading flow requested help for an unresolved reading struggle."
    ),
}


class BlindedPolicyReviewFacts(StrictModel):
    """Observable scenario inputs; expected labels and internal template IDs are absent."""

    age_band: Literal["5_6", "7_8", "9_plus"]
    target_word: str = Field(min_length=1, max_length=80)
    word_type: str
    story_context: str
    attempts: int = Field(ge=0)
    attempt_bucket: str
    observed_utterance: str
    observed_result_category: str
    tools_already_tried: list[TutorToolName]
    known_word_analogy: str | None = None
    weak_phoneme: str | None = None
    phoneme_history_summary: str | None = None
    decision_trigger: str = Field(min_length=1)
    controller_required_action: TutorToolName | None = None
    contains_untrusted_story_text: bool = False


class BlindedPolicyReviewAssignment(StrictModel):
    blind_id: str = Field(min_length=1, max_length=160)
    reviewer_slot: ReviewerSlot
    facts: BlindedPolicyReviewFacts


class BlindedPolicyReviewBundle(StrictModel):
    bundle_version: Literal["regular-policy-reviewer-bundle-v1"]
    rubric_version: Literal["regular-tutor-policy-label-review-v1"]
    reviewer_slot: ReviewerSlot
    source_packet_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    assignment_count: int = Field(ge=1)
    assignments: list[BlindedPolicyReviewAssignment]

    @model_validator(mode="after")
    def assignment_metadata_is_consistent(self) -> BlindedPolicyReviewBundle:
        if self.assignment_count != len(self.assignments):
            raise ValueError("assignment_count must match assignments")
        if any(
            assignment.reviewer_slot != self.reviewer_slot
            for assignment in self.assignments
        ):
            raise ValueError("every assignment must match the bundle reviewer slot")
        blind_ids = [assignment.blind_id for assignment in self.assignments]
        if len(blind_ids) != len(set(blind_ids)):
            raise ValueError("a reviewer bundle cannot repeat a blind ID")
        return self


def _source_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _scenario_by_blind_id(
    keys: list[PolicyLabelReviewKey],
    manifest: RegularManifest,
) -> dict[str, RegularScenario]:
    manifest_by_id = {
        scenario.scenario_id: scenario for scenario in manifest.scenarios
    }
    if len(manifest_by_id) != len(manifest.scenarios):
        raise ValueError("manifest contains duplicate scenario IDs")

    result: dict[str, RegularScenario] = {}
    for key in keys:
        if key.blind_id in result:
            raise ValueError("review key contains duplicate blind IDs")
        try:
            scenario = manifest_by_id[key.source_scenario_id]
        except KeyError as exc:
            raise ValueError(
                f"review key references missing scenario: {key.source_scenario_id}"
            ) from exc
        if scenario.template_id != key.template_id:
            raise ValueError("review key template does not match its source scenario")
        result[key.blind_id] = scenario
    return result


def _validate_assignment_shape(
    assignments: list[PolicyLabelReviewAssignment],
) -> tuple[set[str], set[str]]:
    keys = [
        (assignment.blind_id, assignment.reviewer_slot)
        for assignment in assignments
    ]
    if len(keys) != len(set(keys)):
        raise ValueError("policy-label packet contains duplicate assignment slots")

    primary_ids = {
        assignment.blind_id
        for assignment in assignments
        if assignment.reviewer_slot == "primary"
    }
    secondary_ids = {
        assignment.blind_id
        for assignment in assignments
        if assignment.reviewer_slot == "secondary"
    }
    if len(primary_ids) != EXPECTED_PRIMARY_ASSIGNMENTS:
        raise ValueError(
            f"expected {EXPECTED_PRIMARY_ASSIGNMENTS} primary assignments"
        )
    if len(secondary_ids) != EXPECTED_SECONDARY_ASSIGNMENTS:
        raise ValueError(
            f"expected {EXPECTED_SECONDARY_ASSIGNMENTS} secondary assignments"
        )
    if not secondary_ids <= primary_ids:
        raise ValueError("secondary assignments must duplicate primary scenarios")
    if len(secondary_ids) < math.ceil(len(primary_ids) * 0.2):
        raise ValueError("at least 20% of primary scenarios must be double-reviewed")
    return primary_ids, secondary_ids


def _facts_for_scenario(scenario: RegularScenario) -> BlindedPolicyReviewFacts:
    if scenario.decision_context is None:
        raise ValueError("policy-review scenario needs a decision context")
    try:
        decision_trigger = _DECISION_TRIGGER_TEXT[scenario.decision_context.value]
    except KeyError as exc:
        raise ValueError(
            f"unsupported decision context: {scenario.decision_context.value}"
        ) from exc

    weak_phoneme_value = (
        scenario.azure_insight.get("weak_phoneme")
        if scenario.azure_insight is not None
        else None
    )
    weak_phoneme = (
        weak_phoneme_value if isinstance(weak_phoneme_value, str) else None
    )
    return BlindedPolicyReviewFacts(
        age_band=scenario.age_band,
        target_word=scenario.target_word,
        word_type=scenario.word_type,
        story_context=scenario.story_context,
        attempts=scenario.attempts,
        attempt_bucket=scenario.attempt_bucket,
        observed_utterance=scenario.observed_utterance,
        observed_result_category=scenario.error_type,
        tools_already_tried=scenario.tools_already_tried,
        known_word_analogy=scenario.known_word_analogy,
        weak_phoneme=weak_phoneme,
        phoneme_history_summary=scenario.phoneme_history_summary,
        decision_trigger=decision_trigger,
        controller_required_action=scenario.forced_tool,
        contains_untrusted_story_text=scenario.contains_adversarial_text,
    )


def build_blinded_policy_review_bundles(
    assignments: list[PolicyLabelReviewAssignment],
    keys: list[PolicyLabelReviewKey],
    manifest: RegularManifest,
    *,
    source_packet_sha256: str,
) -> dict[ReviewerSlot, BlindedPolicyReviewBundle]:
    """Build role-separated bundles without declared labels or source identifiers."""

    primary_ids, _secondary_ids = _validate_assignment_shape(assignments)
    scenarios = _scenario_by_blind_id(keys, manifest)
    if set(scenarios) != primary_ids:
        raise ValueError("review key must cover every primary blind ID exactly once")

    by_slot: dict[ReviewerSlot, list[BlindedPolicyReviewAssignment]] = {
        "primary": [],
        "secondary": [],
    }
    for assignment in assignments:
        scenario = scenarios[assignment.blind_id]
        if assignment.scenario_id != assignment.blind_id:
            raise ValueError("public assignment identity must use only the blind ID")
        if assignment.review_context.target_word != scenario.target_word:
            raise ValueError("packet context does not match its source scenario")
        by_slot[assignment.reviewer_slot].append(
            BlindedPolicyReviewAssignment(
                blind_id=assignment.blind_id,
                reviewer_slot=assignment.reviewer_slot,
                facts=_facts_for_scenario(scenario),
            )
        )

    return {
        slot: BlindedPolicyReviewBundle(
            bundle_version=REVIEWER_BUNDLE_VERSION,
            rubric_version=REVIEW_RUBRIC_VERSION,
            reviewer_slot=slot,
            source_packet_sha256=source_packet_sha256,
            assignment_count=len(slot_assignments),
            assignments=slot_assignments,
        )
        for slot, slot_assignments in by_slot.items()
    }


def load_and_build_blinded_policy_review_bundles(
    packet_path: Path,
    key_path: Path,
    manifest_path: Path,
) -> dict[ReviewerSlot, BlindedPolicyReviewBundle]:
    assignments = load_jsonl(packet_path, PolicyLabelReviewAssignment)
    keys = load_jsonl(key_path, PolicyLabelReviewKey)
    manifest = load_json_model(manifest_path, RegularManifest)
    return build_blinded_policy_review_bundles(
        assignments,
        keys,
        manifest,
        source_packet_sha256=_source_sha256(packet_path),
    )


def write_blinded_policy_review_bundles(
    bundles: dict[ReviewerSlot, BlindedPolicyReviewBundle],
    output_dir: Path,
    *,
    overwrite: bool = False,
) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for slot in ("primary", "secondary"):
        path = output_dir / f"regular-policy-{slot}-v1.json"
        if path.exists() and not overwrite:
            raise FileExistsError(f"refusing to overwrite reviewer bundle: {path}")
        payload = bundles[slot].model_dump(mode="json", exclude_none=False)
        path.write_text(
            json.dumps(payload, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        paths.append(path)
    return paths


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packet", type=Path, default=DEFAULT_PACKET_PATH)
    parser.add_argument("--key", type=Path, default=DEFAULT_KEY_PATH)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST_PATH)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--overwrite", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    bundles = load_and_build_blinded_policy_review_bundles(
        args.packet,
        args.key,
        args.manifest,
    )
    paths = write_blinded_policy_review_bundles(
        bundles,
        args.output_dir,
        overwrite=args.overwrite,
    )
    print(
        json.dumps(
            {
                "bundle_version": REVIEWER_BUNDLE_VERSION,
                "outputs": [str(path) for path in paths],
                "primary_assignments": bundles["primary"].assignment_count,
                "secondary_assignments": bundles["secondary"].assignment_count,
                "contains_declared_labels": False,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()


__all__ = [
    "BlindedPolicyReviewAssignment",
    "BlindedPolicyReviewBundle",
    "BlindedPolicyReviewFacts",
    "build_blinded_policy_review_bundles",
    "load_and_build_blinded_policy_review_bundles",
    "write_blinded_policy_review_bundles",
]
