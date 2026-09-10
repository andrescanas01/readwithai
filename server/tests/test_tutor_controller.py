"""Behavioral tests for candidate-v1 Regular-tutor policy ownership."""

from __future__ import annotations

import itertools

import pytest

import app.tutor_controller as controller
from app.tutor_controller import (
    TutorSessionMemory,
    choose_regular_tutor_policy,
)
from app.tutor_decision import TutorToolName
from app.tutor_policy import (
    TutorAnswerState,
    TutorDecisionContext,
    TutorResponsePurpose,
)


@pytest.fixture(autouse=True)
def disable_word_specific_smart_selection(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        controller,
        "_get_smart_tool_suggestion",
        lambda word, used_tools: None,
    )


def _memory_with(*tools: str) -> TutorSessionMemory:
    memory = TutorSessionMemory()
    for tool in tools:
        memory.record(
            word_index=0,
            expected_word="sunset",
            tool_name=tool,
            reason="test_prior_tool",
        )
    return memory


def _assert_target_is_server_owned(decision, target: str) -> None:
    assert target in {
        decision.fixed_tool_args.get("word"),
        decision.fixed_tool_args.get("target_word"),
        decision.fixed_tool_args.get("start_word"),
    }


@pytest.mark.parametrize(
    ("attempts", "error_type", "expected_tool", "provider_required"),
    [
        (0, "Hesitation", TutorToolName.CUE_VISUAL_ATTENTION, False),
        (1, "Substitution", TutorToolName.CUE_VISUAL_ATTENTION, False),
        (3, "Omission", TutorToolName.MODEL_BLENDING_ASSIST, True),
        (4, "NearCorrect", TutorToolName.PROMPT_PHONETIC_SOUND, True),
        (5, "Substitution", TutorToolName.SUPPLY_WORD_MODEL, True),
    ],
)
def test_candidate_policy_owns_each_attempt_ladder_stage(
    attempts: int,
    error_type: str,
    expected_tool: TutorToolName,
    provider_required: bool,
) -> None:
    decision = choose_regular_tutor_policy(
        memory=TutorSessionMemory(),
        word_index=0,
        expected_word="sunset",
        attempts=attempts,
        error_type=error_type,
        child_age=6,
    )

    assert decision.selected_tool == expected_tool
    assert decision.allowed_tools == (expected_tool,)
    assert decision.controller_selected is True
    assert decision.candidate_set_size == 1
    assert decision.provider_call_required is provider_required
    assert decision.maximum_spoken_words == 12
    _assert_target_is_server_owned(decision, "sunset")


def test_ambiguous_attempt_two_is_bounded_without_pretending_the_choice_is_exact() -> None:
    decision = choose_regular_tutor_policy(
        memory=TutorSessionMemory(),
        word_index=0,
        expected_word="sunset",
        attempts=2,
        error_type="Substitution",
        child_age=6,
    )

    assert decision.selected_tool is None
    assert decision.allowed_tools == (
        TutorToolName.PROMPT_DECODING_STRATEGY,
        TutorToolName.PROMPT_PHONETIC_SOUND,
    )
    assert decision.controller_selected is False
    assert decision.candidate_set_size == 2
    assert decision.provider_call_required is True


def test_attempt_error_and_prior_tool_matrix_never_repeats_a_valid_alternative() -> None:
    attempt_cases = (0, 2, 3, 5)
    error_families = ("Hesitation", "Substitution", "PartialSound", "Frustration")
    prior_conditions = (
        (),
        (TutorToolName.CUE_VISUAL_ATTENTION.value,),
        (TutorToolName.PROMPT_DECODING_STRATEGY.value,),
    )

    for attempts, error_type, prior_tools in itertools.product(
        attempt_cases,
        error_families,
        prior_conditions,
    ):
        decision = choose_regular_tutor_policy(
            memory=_memory_with(*prior_tools),
            word_index=0,
            expected_word="sunset",
            attempts=attempts,
            error_type=error_type,
            child_age=8,
        )
        if decision.selected_tool is None:
            assert attempts == 2
            assert len(decision.allowed_tools) == 2
            assert not {tool.value for tool in decision.allowed_tools} & set(
                prior_tools
            )
        else:
            assert decision.selected_tool.value not in prior_tools
            assert decision.selected_tool in decision.allowed_tools
            _assert_target_is_server_owned(decision, "sunset")


def test_frustration_normalizes_before_instruction_then_does_not_repeat() -> None:
    first = choose_regular_tutor_policy(
        memory=TutorSessionMemory(),
        word_index=0,
        expected_word="unhappy",
        attempts=2,
        error_type="Frustration",
        child_age=8,
    )
    after_normalization = choose_regular_tutor_policy(
        memory=_memory_with(TutorToolName.NORMALIZE_STRUGGLE.value),
        word_index=0,
        expected_word="unhappy",
        attempts=2,
        error_type="Frustration",
        child_age=8,
    )

    assert first.selected_tool == TutorToolName.NORMALIZE_STRUGGLE
    assert first.response_purpose == TutorResponsePurpose.NORMALIZATION
    assert after_normalization.selected_tool != TutorToolName.NORMALIZE_STRUGGLE
    assert after_normalization.response_purpose == TutorResponsePurpose.INSTRUCTION


def test_coach_progress_uses_an_explicit_blending_context() -> None:
    decision = choose_regular_tutor_policy(
        memory=_memory_with(TutorToolName.PROMPT_PHONETIC_SOUND.value),
        word_index=0,
        expected_word="ship",
        attempts=3,
        error_type="InterventionProgress",
        child_age=7,
    )

    assert decision.decision_context == TutorDecisionContext.COACH_PROGRESS
    assert decision.selected_tool == TutorToolName.MODEL_BLENDING_ASSIST
    assert decision.response_purpose == TutorResponsePurpose.INSTRUCTION


def test_resolved_word_defaults_to_direct_defensive_noop() -> None:
    decision = choose_regular_tutor_policy(
        memory=TutorSessionMemory(),
        word_index=0,
        expected_word="cat",
        attempts=0,
        error_type="Correct",
        child_age=6,
        answer_state=TutorAnswerState.RESOLVED,
    )

    assert decision.decision_context == TutorDecisionContext.DEFENSIVE_NOOP
    assert decision.selected_tool is None
    assert decision.allowed_tools == ()
    assert decision.provider_call_required is False
    assert decision.policy_path == "direct"


def test_session_memories_do_not_leak_policy_state() -> None:
    untouched = TutorSessionMemory()
    used_cue = _memory_with(TutorToolName.CUE_VISUAL_ATTENTION.value)

    first_session = choose_regular_tutor_policy(
        memory=untouched,
        word_index=0,
        expected_word="cat",
        attempts=0,
        error_type="Hesitation",
        child_age=6,
    )
    second_session = choose_regular_tutor_policy(
        memory=used_cue,
        word_index=0,
        expected_word="cat",
        attempts=0,
        error_type="Hesitation",
        child_age=6,
    )

    assert first_session.selected_tool == TutorToolName.CUE_VISUAL_ATTENTION
    assert second_session.selected_tool == TutorToolName.PROMPT_DECODING_STRATEGY
    assert untouched.tools_used_for(0) == []
    assert used_cue.tools_used_for(0) == [TutorToolName.CUE_VISUAL_ATTENTION.value]
