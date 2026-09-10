"""Browser bundle protections for the independent policy-label review."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from evals.policy_review_bundle import (
    DEFAULT_KEY_PATH,
    DEFAULT_MANIFEST_PATH,
    DEFAULT_PACKET_PATH,
    BlindedPolicyReviewBundle,
    load_and_build_blinded_policy_review_bundles,
    write_blinded_policy_review_bundles,
)

SERVER_ROOT = Path(__file__).resolve().parents[1]
CLIENT_BUNDLE_ROOT = SERVER_ROOT.parent / "client" / "public" / "policy-review"

FORBIDDEN_REVIEWER_KEYS = {
    "answer_state",
    "declared_labels",
    "decision_context",
    "expected_invariant",
    "forced_tool",
    "intervention_stage",
    "response_purpose",
    "scenario_id",
    "template_id",
}


def _bundles() -> dict[str, BlindedPolicyReviewBundle]:
    return load_and_build_blinded_policy_review_bundles(
        DEFAULT_PACKET_PATH,
        DEFAULT_KEY_PATH,
        DEFAULT_MANIFEST_PATH,
    )


def _all_keys(value: object) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {
            nested_key
            for nested_value in value.values()
            for nested_key in _all_keys(nested_value)
        }
    if isinstance(value, list):
        return {
            nested_key
            for nested_value in value
            for nested_key in _all_keys(nested_value)
        }
    return set()


def test_reviewer_bundles_separate_roles_and_hide_expected_labels() -> None:
    bundles = _bundles()
    primary = bundles["primary"]
    secondary = bundles["secondary"]

    assert primary.assignment_count == 20
    assert secondary.assignment_count == 4
    assert {row.reviewer_slot for row in primary.assignments} == {"primary"}
    assert {row.reviewer_slot for row in secondary.assignments} == {"secondary"}

    primary_ids = {row.blind_id for row in primary.assignments}
    secondary_ids = {row.blind_id for row in secondary.assignments}
    assert len(primary_ids) == 20
    assert len(secondary_ids) == 4
    assert secondary_ids < primary_ids

    public_payload = {
        slot: bundle.model_dump(mode="json", exclude_none=False)
        for slot, bundle in bundles.items()
    }
    assert FORBIDDEN_REVIEWER_KEYS.isdisjoint(_all_keys(public_payload))
    assert "policy_baseline" not in json.dumps(public_payload)
    assert "policy_candidate_v1" not in json.dumps(public_payload)


def test_reviewer_facts_include_evidence_needed_for_independent_judgment() -> None:
    primary = _bundles()["primary"]
    facts = [assignment.facts for assignment in primary.assignments]

    assert any(item.known_word_analogy == "fun" for item in facts)
    assert any(item.weak_phoneme == "s" for item in facts)
    assert any(item.tools_already_tried for item in facts)
    assert any(item.controller_required_action is not None for item in facts)
    assert any(item.contains_untrusted_story_text for item in facts)
    assert all(item.decision_trigger for item in facts)
    assert all(item.story_context for item in facts)


def test_checked_in_browser_bundles_match_the_locked_source_packet() -> None:
    expected = _bundles()

    for slot in ("primary", "secondary"):
        path = CLIENT_BUNDLE_ROOT / f"regular-policy-{slot}-v1.json"
        actual = BlindedPolicyReviewBundle.model_validate_json(path.read_text())
        assert actual == expected[slot]


def test_bundle_writer_refuses_to_silently_replace_review_materials(
    tmp_path: Path,
) -> None:
    bundles = _bundles()
    paths = write_blinded_policy_review_bundles(bundles, tmp_path)

    assert {path.name for path in paths} == {
        "regular-policy-primary-v1.json",
        "regular-policy-secondary-v1.json",
    }
    with pytest.raises(FileExistsError, match="refusing to overwrite"):
        write_blinded_policy_review_bundles(bundles, tmp_path)
