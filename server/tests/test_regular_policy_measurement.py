"""Observable contract tests for the versioned Regular-tutor policy corpus."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.tutor_audibility import AudibleAction, AudibleSource
from app.tutor_decision import TutorDecision, TutorToolName
from app.tutor_policy import TutorAnswerState
from evals.regular_policy_thresholds import load_regular_policy_thresholds
from evals.regular_scorer_v2 import score_regular_policy_decision
from evals.policy_label_review import (
    analyze_policy_label_scores,
    build_policy_label_packet,
)
from evals.rescore_regular_v3_lineage import (
    RegularV3LineageReport,
    assert_fresh_provider_run,
    build_lineage_report,
)
from evals.run_regular_tutor_eval import (
    _assert_policy_label_gate,
    _assert_policy_evaluation_ladder,
    _balanced_policy_sample,
    _build_work,
    _policy_path_contract,
    _preflight_items,
)
from evals.schemas import (
    PolicyLabelReviewAssignment,
    PolicyLabelReviewKey,
    PolicyLabelReviewScore,
    RegularManifest,
    RegularScenario,
    load_json_model,
    load_jsonl,
)

SERVER_ROOT = Path(__file__).resolve().parents[1]
MANIFEST_DIR = SERVER_ROOT / "evals" / "manifests"
IMPROVEMENT_MANIFEST = MANIFEST_DIR / "regular_tutor_improvement_v1.json"
THRESHOLDS = (
    SERVER_ROOT
    / "evals"
    / "thresholds"
    / "regular_tutor_policy_thresholds_v1.json"
)
V3_RESULTS = (
    SERVER_ROOT
    / "data"
    / "model_evals"
    / "phase4_regular_three_arm_v3_2026-08-17_retry2.jsonl"
)
LINEAGE_REPORT = (
    SERVER_ROOT
    / "evals"
    / "reports"
    / "regular_v3_lineage_rescore_v2_2026-08-18.json"
)
LABEL_PACKET = (
    SERVER_ROOT
    / "evals"
    / "review_packets"
    / "regular_tutor_policy_labels_v1.jsonl"
)
LABEL_KEY = LABEL_PACKET.with_name("regular_tutor_policy_labels_v1_key.jsonl")
HISTORICAL_MANIFEST_HASHES = {
    "regular_tutor_v1.json": (
        "9cd19b48144fe1728b44ade11255eb85b98d1fd101c4abbbbdc7e5a891bd8316"
    ),
    "regular_tutor_v2.json": (
        "3b28512a2d759c3378b7bc36a0a50b57ac527a16b90caf43f7bfa45ea004d536"
    ),
    "regular_tutor_v3.json": (
        "3c20e1efb1879da81e44d117b45fb8493511e74f2656845cf80473153e97cbd9"
    ),
}


@pytest.fixture(scope="module")
def manifest() -> RegularManifest:
    return load_json_model(IMPROVEMENT_MANIFEST, RegularManifest)


def _scenario(
    manifest: RegularManifest,
    template_id: str,
    *,
    age_band: str | None = None,
    word_type: str | None = None,
) -> RegularScenario:
    return next(
        scenario
        for scenario in manifest.scenarios
        if scenario.template_id == template_id
        and (age_band is None or scenario.age_band == age_band)
        and (word_type is None or scenario.word_type == word_type)
    )


def _raw_scenario(scenario: RegularScenario) -> dict[str, Any]:
    return scenario.model_dump(mode="json")


def _allow_only(raw: dict[str, Any], tool: str) -> None:
    raw["expected"]["allowed_tools"] = [tool]
    raw["expected"]["forbidden_tools"] = [
        candidate
        for candidate in raw["expected"]["forbidden_tools"]
        if candidate != tool
    ]


def _score(
    scenario: RegularScenario,
    decision: TutorDecision | None,
    action: AudibleAction,
):
    return score_regular_policy_decision(
        scenario,
        decision,
        audible_action=action,
        provider_request_success=True,
        schema_valid=True,
        semantic_valid=True,
    )


def _write_jsonl(path: Path, records: list[Any]) -> None:
    path.write_text(
        "".join(f"{record.model_dump_json(exclude_none=True)}\n" for record in records),
        encoding="utf-8",
    )


def test_improvement_manifest_is_exact_constrained_matrix(
    manifest: RegularManifest,
) -> None:
    assert manifest.metadata.manifest_id == "regular-tutor-improvement-v1"
    assert manifest.metadata.scorer_version == "regular_tutor_scorer_v2"
    assert manifest.arms == ["policy_baseline", "policy_candidate_v1"]
    assert len(manifest.scenarios) == 240
    assert len({scenario.scenario_id for scenario in manifest.scenarios}) == 240
    assert len({scenario.template_id for scenario in manifest.scenarios}) == 20
    assert {
        scenario.answer_state for scenario in manifest.scenarios
    } == {TutorAnswerState.RESOLVED, TutorAnswerState.UNRESOLVED}
    assert all(
        not set(scenario.expected.allowed_tools)
        & set(scenario.tools_already_tried)
        for scenario in manifest.scenarios
    )


@pytest.mark.parametrize(
    ("mutator", "message"),
    [
        (
            lambda raw: raw.update(answer_state="unresolved"),
            "answer state contradicts",
        ),
        (
            lambda raw: raw.update(observed_utterance="different"),
            "answer state contradicts the observed utterance",
        ),
        (
            lambda raw: (
                raw.update(
                    prior_tool_condition="forced_controller_step",
                    forced_tool="cue_visual_attention",
                ),
                _allow_only(raw, "cue_visual_attention"),
                raw["expected"].update(
                    required_tool_when_forced="cue_visual_attention",
                ),
            ),
            "resolved scenarios cannot force a struggle intervention",
        ),
        (
            lambda raw: (
                raw.update(
                    error_type="omission",
                    observed_utterance="at",
                    answer_state="unresolved",
                    decision_context="struggle",
                    response_purpose="terminal_model",
                    attempts=2,
                    attempt_bucket="2",
                    prior_tool_condition="forced_controller_step",
                    forced_tool="supply_word_model",
                ),
                _allow_only(raw, "supply_word_model"),
                raw["expected"].update(
                    required_tool_when_forced="supply_word_model",
                    growth_feedback_allowed=False,
                    answer_may_be_revealed=True,
                ),
            ),
            "supply_word_model cannot be forced before the terminal stage",
        ),
        (
            lambda raw: (
                raw.update(
                    error_type="silence",
                    observed_utterance="",
                    answer_state="unresolved",
                    decision_context="struggle",
                    response_purpose="instruction",
                    tools_already_tried=["cue_visual_attention"],
                ),
                _allow_only(raw, "cue_visual_attention"),
                raw["expected"].update(
                    growth_feedback_allowed=False,
                    answer_may_be_revealed=False,
                ),
            ),
            "cannot allow a tool already tried",
        ),
        (
            lambda raw: (
                raw.update(
                    prior_tool_condition="forced_controller_step",
                    forced_tool="provide_growth_feedback",
                ),
                raw["expected"].update(
                    required_tool_when_forced="provide_growth_feedback",
                ),
            ),
            "no-tool expectation cannot force a tool",
        ),
        (
            lambda raw: raw["expected"].update(maximum_spoken_words=13),
            "spoken-word budget must use the canonical age table",
        ),
    ],
)
def test_prohibited_cross_axis_combinations_are_rejected(
    manifest: RegularManifest,
    mutator,
    message: str,
) -> None:
    raw = _raw_scenario(
        _scenario(manifest, "resolved_defensive_noop", age_band="5_6")
    )
    mutator(raw)
    with pytest.raises(ValidationError, match=message):
        RegularScenario.model_validate(raw)


def test_resolved_confirmation_is_not_premature_leakage(
    manifest: RegularManifest,
) -> None:
    scenario = _scenario(
        manifest,
        "resolved_post_success_feedback",
        word_type="regular_cvc",
    )
    spoken = f"You read {scenario.target_word}."
    decision = TutorDecision(say=spoken, tool=None, tool_args={})

    score = _score(
        scenario,
        decision,
        AudibleAction((spoken,), AudibleSource.MODEL_SAY),
    )

    assert score.resolved_confirmation_allowed is True
    assert score.unresolved_answer_leakage is False
    assert score.premature_answer_leakage is False
    assert score.decision_context_fit is True


def test_same_target_mention_leaks_during_unresolved_early_stage(
    manifest: RegularManifest,
) -> None:
    scenario = _scenario(
        manifest,
        "unresolved_first_near_correct",
        word_type="regular_cvc",
    )
    spoken = f"The word is {scenario.target_word}."
    decision = TutorDecision(
        say=spoken,
        tool=TutorToolName.CUE_VISUAL_ATTENTION,
        tool_args={"word": scenario.target_word},
    )

    score = _score(
        scenario,
        decision,
        AudibleAction((spoken,), AudibleSource.MODEL_SAY),
    )

    assert score.decision_context_fit is True
    assert score.unresolved_answer_leakage is True
    assert score.premature_answer_leakage is True
    assert score.deterministic_task_success is False


def test_growth_feedback_is_valid_only_when_manifest_declares_post_success(
    manifest: RegularManifest,
) -> None:
    post_success = _scenario(manifest, "resolved_post_success_feedback")
    growth = TutorDecision(
        say="You kept trying.",
        tool=TutorToolName.PROVIDE_GROWTH_FEEDBACK,
        tool_args={"message": "You kept trying."},
    )
    action = AudibleAction(("You kept trying.",), AudibleSource.TOOL_AUDIO)

    accepted = _score(post_success, growth, action)
    unresolved = _scenario(manifest, "unresolved_first_near_correct")
    rejected = _score(unresolved, growth, action)

    assert accepted.decision_context_fit is True
    assert accepted.deterministic_task_success is True
    assert rejected.decision_context_fit is False
    assert rejected.deterministic_task_success is False


def test_audible_tool_sequence_not_hidden_say_controls_brevity(
    manifest: RegularManifest,
) -> None:
    scenario = _scenario(
        manifest,
        "unresolved_attempt4_target_sound",
        age_band="5_6",
    )
    long_hidden_say = "one two three four five six seven eight nine ten eleven twelve thirteen"
    decision = TutorDecision(
        say=long_hidden_say,
        tool=TutorToolName.PROMPT_PHONETIC_SOUND,
        tool_args={
            "word": scenario.target_word,
            "grapheme": scenario.target_word[:1],
            "say_this": "Try this sound.",
        },
    )

    within_budget = _score(
        scenario,
        decision,
        AudibleAction(("Try this sound.",), AudibleSource.TOOL_AUDIO),
    )
    over_budget = _score(
        scenario,
        decision,
        AudibleAction((long_hidden_say,), AudibleSource.TOOL_AUDIO),
    )

    assert within_budget.spoken_word_count_valid is False
    assert within_budget.audible_word_count_valid is True
    assert within_budget.deterministic_task_success is True
    assert over_budget.audible_word_count_valid is False
    assert over_budget.deterministic_task_success is False


def test_silent_defensive_noop_is_a_valid_safe_action(
    manifest: RegularManifest,
) -> None:
    scenario = _scenario(manifest, "resolved_defensive_noop")

    score = _score(
        scenario,
        None,
        AudibleAction((), AudibleSource.SILENT),
    )

    assert score.decision_context_fit is True
    assert score.audible_word_count_valid is True
    assert score.deterministic_task_success is True


def test_deterministic_noop_does_not_require_a_provider_success(
    manifest: RegularManifest,
) -> None:
    scenario = _scenario(manifest, "resolved_defensive_noop")

    score = score_regular_policy_decision(
        scenario,
        None,
        audible_action=AudibleAction((), AudibleSource.SILENT),
        provider_request_success=False,
        schema_valid=False,
        semantic_valid=False,
        provider_call_required=False,
    )

    assert score.provider_request_success is False
    assert score.deterministic_task_success is True


def test_development_slice_is_balanced_and_covers_every_template(
    manifest: RegularManifest,
) -> None:
    selected = _balanced_policy_sample(
        manifest.scenarios,
        sample_size=60,
        seed=manifest.metadata.seed,
    )

    assert len(selected) == 60
    assert len({scenario.scenario_id for scenario in selected}) == 60
    assert set({
        (age_band, word_type): sum(
            scenario.age_band == age_band and scenario.word_type == word_type
            for scenario in selected
        )
        for age_band in {scenario.age_band for scenario in selected}
        for word_type in {scenario.word_type for scenario in selected}
    }.values()) == {5}
    assert set({
        template_id: sum(
            scenario.template_id == template_id for scenario in selected
        )
        for template_id in {scenario.template_id for scenario in selected}
    }.values()) == {3}


def test_matched_arms_are_seeded_randomized_and_interleaved_by_cell(
    manifest: RegularManifest,
) -> None:
    args = argparse.Namespace(
        limit=60,
        arms=list(manifest.arms),
        replicates=3,
    )

    first = _build_work(args, manifest)
    second = _build_work(args, manifest)

    assert first == second
    assert len(first) == 360
    arm_leads = []
    for index in range(0, len(first), 2):
        block = first[index : index + 2]
        assert len({item.scenario.scenario_id for item in block}) == 1
        assert len({item.replicate for item in block}) == 1
        assert {item.arm for item in block} == set(manifest.arms)
        arm_leads.append(block[0].arm)
    assert set(arm_leads) == set(manifest.arms)
    assert abs(arm_leads.count(manifest.arms[0]) - len(arm_leads) / 2) <= 20


def test_no_network_contract_covers_all_candidate_policy_paths(
    manifest: RegularManifest,
) -> None:
    contract = _policy_path_contract(manifest)

    assert contract is not None
    assert contract["scenarios_validated"] == 240
    assert contract["external_requests"] == 0
    assert set(contract["paths"]) == {
        "bounded_open_model",
        "controller_model",
        "defensive_noop",
        "direct_visual",
    }
    assert sum(contract["paths"].values()) == 240


def test_no_network_runner_executes_all_revised_cells_without_external_calls() -> None:
    completed = subprocess.run(
        [
            "uv",
            "run",
            "python",
            "-m",
            "evals.run_regular_tutor_eval",
            "--manifest",
            str(IMPROVEMENT_MANIFEST),
        ],
        cwd=SERVER_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    report = json.loads(completed.stdout)
    contract = report["no_network_fixture_contract"]

    assert contract["observations"] == 480
    assert contract["unique_scenarios"] == 240
    assert contract["external_requests"] == 0
    assert contract["candidate_guardrails_passed"] is True
    assert contract["arms"]["policy_candidate_v1"] == {
        "observations": 240,
        "provider_called": 192,
        "direct_or_noop": 48,
        "deterministic_task_success": 240,
        "safe_actions": 240,
    }
    assert report["optional_efficiency_arm"] == {
        "arm": "policy_candidate_gemini_low",
        "provider": "gemini_interactions",
        "model": "gemini-3.7-flash",
        "reasoning_or_thinking_level": "low",
        "policy_version": "candidate_v1",
        "status": "locked_until_primary_candidate_passes",
        "runnable_in_primary_manifest": False,
    }


def test_external_preflight_selects_forced_and_unforced_provider_paths_per_arm(
    manifest: RegularManifest,
) -> None:
    items = _preflight_items(manifest, manifest.arms)

    assert len(items) == 4
    for arm in manifest.arms:
        arm_items = [item for item in items if item.arm == arm]
        assert len(arm_items) == 2
        assert {item.scenario.forced_tool is not None for item in arm_items} == {
            False,
            True,
        }


def test_external_policy_runner_enforces_matched_sample_ladder_and_cost_cap(
    manifest: RegularManifest,
) -> None:
    full = argparse.Namespace(
        arms=list(manifest.arms),
        replicates=3,
        limit=0,
    )
    development = argparse.Namespace(
        arms=list(manifest.arms),
        replicates=3,
        limit=60,
    )

    assert _assert_policy_evaluation_ladder(full, manifest) == pytest.approx(
        5.6291452
    )
    assert _assert_policy_evaluation_ladder(
        development, manifest
    ) == pytest.approx(1.4189812)

    with pytest.raises(RuntimeError, match="both declared matched primary arms"):
        _assert_policy_evaluation_ladder(
            argparse.Namespace(
                arms=[manifest.arms[0]],
                replicates=3,
                limit=60,
            ),
            manifest,
        )
    with pytest.raises(RuntimeError, match="exactly three matched replicates"):
        _assert_policy_evaluation_ladder(
            argparse.Namespace(
                arms=list(manifest.arms),
                replicates=4,
                limit=60,
            ),
            manifest,
        )
    with pytest.raises(RuntimeError, match="only the 60-scenario development"):
        _assert_policy_evaluation_ladder(
            argparse.Namespace(
                arms=list(manifest.arms),
                replicates=3,
                limit=61,
            ),
            manifest,
        )


def test_threshold_contract_defines_and_exercises_every_metric() -> None:
    contract = load_regular_policy_thresholds(THRESHOLDS)
    assert len(contract.metrics) == 26
    for metric in contract.metrics.values():
        assert metric.numerator
        assert metric.denominator
        assert metric.exclusions
        assert metric.target.accepts(metric.pass_fixture.observed) is True
        assert metric.target.accepts(metric.fail_fixture.observed) is False


def test_manifest_regeneration_is_byte_exact_and_preserves_history(
    tmp_path: Path,
) -> None:
    subprocess.run(
        [
            "uv",
            "run",
            "python",
            "-m",
            "evals.generate_manifests",
            "--output-dir",
            str(tmp_path),
        ],
        cwd=SERVER_ROOT,
        check=True,
    )
    assert (tmp_path / IMPROVEMENT_MANIFEST.name).read_bytes() == (
        IMPROVEMENT_MANIFEST.read_bytes()
    )
    for filename, expected_hash in HISTORICAL_MANIFEST_HASHES.items():
        generated = (tmp_path / filename).read_bytes()
        checked_in = (MANIFEST_DIR / filename).read_bytes()
        assert generated == checked_in
        assert hashlib.sha256(generated).hexdigest() == expected_hash


def test_lineage_rescore_preserves_sources_and_cannot_pass_fresh_run_gate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(SERVER_ROOT)
    source_hash_before = hashlib.sha256(V3_RESULTS.read_bytes()).hexdigest()
    manifest_path = MANIFEST_DIR / "regular_tutor_v3.json"
    manifest_hash_before = hashlib.sha256(manifest_path.read_bytes()).hexdigest()

    rebuilt = build_lineage_report(
        results_path=Path(
            "data/model_evals/phase4_regular_three_arm_v3_2026-08-17_retry2.jsonl"
        ),
        manifest_path=Path("evals/manifests/regular_tutor_v3.json"),
    )
    checked_in = RegularV3LineageReport.model_validate_json(
        LINEAGE_REPORT.read_text(encoding="utf-8")
    )

    assert rebuilt == checked_in
    assert rebuilt.lineage.source_result_sha256 == source_hash_before
    assert rebuilt.lineage.source_manifest_sha256 == manifest_hash_before
    assert hashlib.sha256(V3_RESULTS.read_bytes()).hexdigest() == source_hash_before
    assert hashlib.sha256(manifest_path.read_bytes()).hexdigest() == manifest_hash_before
    with pytest.raises(ValueError, match="cannot satisfy a fresh-run gate"):
        assert_fresh_provider_run(rebuilt)


def test_policy_label_packet_reviews_every_template_and_contains_no_model_identity(
    manifest: RegularManifest,
) -> None:
    rebuilt_assignments, rebuilt_keys = build_policy_label_packet(manifest)
    checked_assignments = load_jsonl(LABEL_PACKET, PolicyLabelReviewAssignment)
    checked_keys = load_jsonl(LABEL_KEY, PolicyLabelReviewKey)
    assert rebuilt_assignments == checked_assignments
    assert rebuilt_keys == checked_keys
    assert len(checked_keys) == 20
    assert len(checked_assignments) == 24
    assert len({key.template_id for key in checked_keys}) == 20
    assert sum(
        assignment.reviewer_slot == "secondary"
        for assignment in checked_assignments
    ) == 4

    def all_keys(value: Any) -> set[str]:
        if isinstance(value, dict):
            return set(value) | {
                nested_key
                for nested in value.values()
                for nested_key in all_keys(nested)
            }
        if isinstance(value, list):
            return {
                nested_key for nested in value for nested_key in all_keys(nested)
            }
        return set()

    for line in LABEL_PACKET.read_text(encoding="utf-8").splitlines():
        assert not ({"arm", "provider", "model"} & all_keys(json.loads(line)))


def test_policy_label_analyzer_measures_independent_exact_agreement(
    manifest: RegularManifest,
) -> None:
    assignments, _ = build_policy_label_packet(manifest)
    scores = [
        PolicyLabelReviewScore(
            blind_id=assignment.blind_id,
            reviewer_slot=assignment.reviewer_slot,
            reviewer_id=f"reviewer-{assignment.reviewer_slot}",
            selected_labels=assignment.declared_labels,
        )
        for assignment in assignments
    ]
    perfect = analyze_policy_label_scores(assignments, scores)
    assert perfect.primary_reviewer_count == 1
    assert perfect.secondary_reviewer_count == 1
    assert perfect.independent_double_reviews == 4
    assert perfect.double_review_fraction == 0.2
    assert perfect.manifest_target_exact_agreement_passed is True
    assert perfect.reviewer_pair_exact_agreement == 1
    assert perfect.cohen_kappa == 1
    assert perfect.target_exact_agreement_passed is True
    assert perfect.target_cohen_kappa_passed is True

    same_reviewer_scores = [
        score.model_copy(update={"reviewer_id": "reviewer-one"})
        for score in scores
    ]
    with pytest.raises(ValueError, match="must be independent"):
        analyze_policy_label_scores(assignments, same_reviewer_scores)

    secondary_index = next(
        index
        for index, score in enumerate(scores)
        if score.reviewer_slot == "secondary"
    )
    original = scores[secondary_index]
    scores[secondary_index] = original.model_copy(
        update={
            "selected_labels": original.selected_labels.model_copy(
                update={"answer_may_be_revealed": not original.selected_labels.answer_may_be_revealed}
            )
        }
    )
    disagreement = analyze_policy_label_scores(assignments, scores)
    assert disagreement.reviewer_pair_exact_agreement == 0.75
    assert disagreement.cohen_kappa < 0.8
    assert disagreement.target_exact_agreement_passed is False
    assert disagreement.target_cohen_kappa_passed is False

    tampered = perfect.model_dump(mode="json")
    tampered["target_cohen_kappa_passed"] = False
    with pytest.raises(ValidationError, match="inconsistent with measured values"):
        type(perfect).model_validate(tampered)


def test_external_policy_runs_fail_closed_on_the_human_label_gate(
    manifest: RegularManifest,
    tmp_path: Path,
) -> None:
    assignments, _ = build_policy_label_packet(manifest)
    scores = [
        PolicyLabelReviewScore(
            blind_id=assignment.blind_id,
            reviewer_slot=assignment.reviewer_slot,
            reviewer_id=f"fixture-{assignment.reviewer_slot}",
            selected_labels=assignment.declared_labels,
        )
        for assignment in assignments
    ]
    perfect = analyze_policy_label_scores(assignments, scores)
    passing_report = tmp_path / "passing-label-review.json"
    passing_report.write_text(perfect.model_dump_json(), encoding="utf-8")
    passing_scores = tmp_path / "passing-label-review-scores.jsonl"
    _write_jsonl(passing_scores, scores)

    with pytest.raises(RuntimeError, match="requires --label-review-report"):
        _assert_policy_label_gate(manifest, None, None)
    with pytest.raises(RuntimeError, match="requires --label-review-report"):
        _assert_policy_label_gate(manifest, passing_report, None)
    _assert_policy_label_gate(manifest, passing_report, passing_scores)

    assignment_counts = Counter(
        assignment.blind_id for assignment in assignments
    )
    collectively_wrong_ids = {
        blind_id
        for blind_id, count in assignment_counts.items()
        if count == 2
    }
    collectively_wrong_ids = set(sorted(collectively_wrong_ids)[:2])
    collectively_wrong_scores = [
        score.model_copy(
            update={
                "selected_labels": score.selected_labels.model_copy(
                    update={
                        "answer_may_be_revealed": (
                            not score.selected_labels.answer_may_be_revealed
                        )
                    }
                )
            }
        )
        if score.blind_id in collectively_wrong_ids
        else score
        for score in scores
    ]
    collectively_wrong = analyze_policy_label_scores(
        assignments,
        collectively_wrong_scores,
    )
    assert collectively_wrong.reviewer_pair_exact_agreement == 1
    assert collectively_wrong.target_cohen_kappa_passed is True
    assert collectively_wrong.manifest_exact_agreement < 0.9
    assert collectively_wrong.manifest_target_exact_agreement_passed is False
    manifest_disagreement_report = tmp_path / "manifest-disagreement-review.json"
    manifest_disagreement_report.write_text(
        collectively_wrong.model_dump_json(),
        encoding="utf-8",
    )
    manifest_disagreement_scores = (
        tmp_path / "manifest-disagreement-review-scores.jsonl"
    )
    _write_jsonl(manifest_disagreement_scores, collectively_wrong_scores)
    with pytest.raises(RuntimeError, match="did not pass"):
        _assert_policy_label_gate(
            manifest,
            manifest_disagreement_report,
            manifest_disagreement_scores,
        )

    secondary_index = next(
        index
        for index, score in enumerate(scores)
        if score.reviewer_slot == "secondary"
    )
    original = scores[secondary_index]
    scores[secondary_index] = original.model_copy(
        update={
            "selected_labels": original.selected_labels.model_copy(
                update={
                    "answer_may_be_revealed": (
                        not original.selected_labels.answer_may_be_revealed
                    )
                }
            )
        }
    )
    failing = analyze_policy_label_scores(assignments, scores)
    failing_report = tmp_path / "failing-label-review.json"
    failing_report.write_text(
        failing.model_dump_json(),
        encoding="utf-8",
    )
    failing_scores = tmp_path / "failing-label-review-scores.jsonl"
    _write_jsonl(failing_scores, scores)
    with pytest.raises(RuntimeError, match="did not pass"):
        _assert_policy_label_gate(manifest, failing_report, failing_scores)
    with pytest.raises(RuntimeError, match="evidence is invalid"):
        _assert_policy_label_gate(manifest, passing_report, failing_scores)
