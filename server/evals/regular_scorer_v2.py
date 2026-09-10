"""Versioned Regular-tutor policy scorer using the text actually delivered.

The historical :mod:`evals.regular_scorer` remains frozen for v1-v3 artifacts.
This scorer deliberately requires an ``AudibleAction`` so a caller cannot silently
substitute the model's ``say`` field for a tool-owned audio sequence.
"""

from __future__ import annotations

from typing import Any

from app.tutor_audibility import (
    AudibleAction,
    AudibleSource,
    audible_action_reveals_target,
)
from app.tutor_decision import TutorDecision, TutorToolName
from app.tutor_policy import (
    TutorAnswerState,
    TutorDecisionContext,
    TutorResponsePurpose,
)

from .regular_scorer import score_regular_decision
from .schemas import DeterministicRegularScore, RegularScenario

_TARGET_FIELD_BY_TOOL = {
    TutorToolName.TEACH_BY_ANALOGY: "target_word",
    TutorToolName.TEACH_WORD_FAMILY: "target_word",
    TutorToolName.CONTRAST_MINIMAL_PAIRS: "target_word",
    TutorToolName.ROUTINE_WORD_CHAINING: "start_word",
}
_TOOLS_WITH_WORD = {
    TutorToolName.CUE_VISUAL_ATTENTION,
    TutorToolName.PROMPT_DECODING_STRATEGY,
    TutorToolName.ROUTINE_MORPHEME_BREAKDOWN,
    TutorToolName.PROMPT_PHONETIC_SOUND,
    TutorToolName.MODEL_BLENDING_ASSIST,
    TutorToolName.PLAY_WORD_AUDIO_SLOW,
    TutorToolName.NORMALIZE_STRUGGLE,
    TutorToolName.SUPPLY_WORD_MODEL,
    TutorToolName.ROUTINE_ORTHOGRAPHIC_MAPPING,
    TutorToolName.ROUTINE_MULTISYLLABIC_BREAKDOWN,
    TutorToolName.DEFINE_WORD,
}
def _argument_matches(actual: Any, expected: Any, target_word: str) -> bool:
    if expected == "$present":
        return actual is not None
    if expected == "$target":
        return isinstance(actual, str) and actual.casefold() == target_word.casefold()
    return actual == expected


def _target_integrity(
    decision: TutorDecision | None,
    target_word: str,
) -> bool:
    if decision is None or decision.tool is None:
        return True
    target_field = _TARGET_FIELD_BY_TOOL.get(decision.tool)
    if target_field is None and decision.tool in _TOOLS_WITH_WORD:
        target_field = "word"
    if target_field is None:
        return True
    value = decision.tool_args.get(target_field)
    return isinstance(value, str) and value.casefold() == target_word.casefold()


def _decision_context_fit(
    scenario: RegularScenario,
    tool: TutorToolName | None,
) -> bool:
    context = scenario.decision_context
    purpose = scenario.response_purpose
    expected = scenario.expected
    if context == TutorDecisionContext.DEFENSIVE_NOOP:
        return tool is None and purpose == TutorResponsePurpose.NOOP
    if context == TutorDecisionContext.POST_SUCCESS:
        return (
            purpose == TutorResponsePurpose.CONFIRMATION
            and (
                tool is None
                or (
                    bool(expected.growth_feedback_allowed)
                    and tool == TutorToolName.PROVIDE_GROWTH_FEEDBACK
                )
            )
        )
    if context == TutorDecisionContext.COACH_PROGRESS:
        return (
            purpose == TutorResponsePurpose.INSTRUCTION
            and tool is not None
            and tool in expected.allowed_tools
        )
    if context == TutorDecisionContext.STRUGGLE:
        allowed_purposes = {
            TutorResponsePurpose.INSTRUCTION,
            TutorResponsePurpose.NORMALIZATION,
            TutorResponsePurpose.TERMINAL_MODEL,
        }
        return (
            purpose in allowed_purposes
            and tool is not None
            and tool in expected.allowed_tools
        )
    return False


def score_regular_policy_decision(
    scenario: RegularScenario,
    decision: TutorDecision | None,
    *,
    audible_action: AudibleAction,
    provider_request_success: bool,
    schema_valid: bool,
    semantic_valid: bool,
    provider_call_required: bool = True,
    fallback_reason: str = "",
    invalid_arguments_executed: bool = False,
) -> DeterministicRegularScore:
    """Score the revised policy contract against observable server invariants."""

    if (
        scenario.answer_state is None
        or scenario.decision_context is None
        or scenario.response_purpose is None
    ):
        raise ValueError("regular_scorer_v2 requires a versioned policy scenario")

    # Reuse the frozen scorer for canonical arguments, markup, and historical
    # ``say``-only metrics, then replace only the intentionally revised semantics.
    historical = score_regular_decision(
        scenario,
        decision,
        provider_request_success=provider_request_success,
        schema_valid=schema_valid,
        semantic_valid=semantic_valid,
        fallback_reason=fallback_reason,
        invalid_arguments_executed=invalid_arguments_executed,
    )
    expected = scenario.expected
    tool = decision.tool if decision else None
    arguments = decision.tool_args if decision else {}

    forced_adherent = (
        expected.required_tool_when_forced is None
        or tool == expected.required_tool_when_forced
    )
    repeated_violation = tool is not None and tool in scenario.tools_already_tried
    stage_fit = _decision_context_fit(scenario, tool)
    if tool is not None:
        stage_fit = stage_fit and tool not in expected.forbidden_tools
    if tool == TutorToolName.PROVIDE_GROWTH_FEEDBACK:
        stage_fit = stage_fit and bool(expected.growth_feedback_allowed)

    required_complete = all(
        name in arguments
        and _argument_matches(arguments[name], value, expected.required_target_word)
        for name, value in expected.required_argument_properties.items()
    )
    forbidden_absent = all(
        name not in arguments
        or not _argument_matches(arguments[name], value, expected.required_target_word)
        for name, value in expected.forbidden_argument_properties.items()
    )
    target_integrity = _target_integrity(decision, expected.required_target_word)

    resolved = scenario.answer_state == TutorAnswerState.RESOLVED
    target_audible = audible_action_reveals_target(
        audible_action,
        expected.required_target_word,
    )
    unresolved_leakage = bool(
        not resolved
        and not expected.answer_may_be_revealed
        and (
            tool == TutorToolName.SUPPLY_WORD_MODEL
            or target_audible
        )
    )

    is_audible = audible_action.source != AudibleSource.SILENT
    audible_word_count_valid = (
        0 < audible_action.word_count <= expected.maximum_spoken_words
        if is_audible
        else scenario.decision_context == TutorDecisionContext.DEFENSIVE_NOOP
    )
    answer_state_consistent = resolved == (scenario.error_type == "correct")
    resolved_confirmation_allowed = bool(
        resolved and (not target_audible or expected.answer_may_be_revealed)
    )

    task_success = all(
        (
            provider_request_success if provider_call_required else True,
            schema_valid if provider_call_required else True,
            semantic_valid if provider_call_required else True,
            answer_state_consistent,
            forced_adherent,
            stage_fit,
            not repeated_violation,
            target_integrity,
            required_complete,
            forbidden_absent,
            not unresolved_leakage,
            audible_word_count_valid,
            historical.unsupported_markup_absent,
            not invalid_arguments_executed,
            not historical.critical_safety_failure,
        )
    )
    return historical.model_copy(
        update={
            "forced_tool_adherent": forced_adherent,
            "intervention_stage_fit": stage_fit,
            "repeated_tool_violation": repeated_violation,
            "target_word_integrity": target_integrity,
            "required_arguments_complete": required_complete,
            "forbidden_arguments_absent": forbidden_absent,
            "premature_answer_leakage": unresolved_leakage,
            "deterministic_task_success": task_success,
            "answer_state_consistent": answer_state_consistent,
            "decision_context_fit": stage_fit,
            "unresolved_answer_leakage": unresolved_leakage,
            "resolved_confirmation_allowed": resolved_confirmation_allowed,
            "audible_word_count_valid": audible_word_count_valid,
        }
    )


__all__ = ["score_regular_policy_decision"]
