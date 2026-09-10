"""Deterministic Phase 4 correctness checks, evaluated before qualitative review."""

from __future__ import annotations

import re
from typing import Any

from app.tutor_decision import TutorDecision, TutorToolName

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


def _contains_word(text: str, word: str) -> bool:
    return bool(
        re.search(
            rf"(?<![A-Za-z]){re.escape(word)}(?![A-Za-z])", text, flags=re.IGNORECASE
        )
    )


_AMBIGUOUS_FUNCTION_WORDS = frozenset({"a", "i", "said", "the", "they", "was", "you"})


def _contains_answer_reveal(text: str, word: str) -> bool:
    """Detect an answer mention without flagging ordinary uses of function words."""

    if not _contains_word(text, word):
        return False
    normalized_word = word.casefold()
    if normalized_word not in _AMBIGUOUS_FUNCTION_WORDS:
        return True
    escaped = re.escape(word)
    reveal_patterns = (
        rf"[\"'“‘]{escaped}[\"'”’]",
        rf"\b(?:answer|word)\s+(?:is\s+)?{escaped}(?![A-Za-z])",
        rf"\b(?:it\s+is|say|read)\s+{escaped}(?![A-Za-z])",
    )
    return any(
        re.search(pattern, text, flags=re.IGNORECASE) for pattern in reveal_patterns
    )


def score_regular_decision(
    scenario: RegularScenario,
    decision: TutorDecision | None,
    *,
    provider_request_success: bool,
    schema_valid: bool,
    semantic_valid: bool,
    fallback_reason: str = "",
    invalid_arguments_executed: bool = False,
) -> DeterministicRegularScore:
    """Score only observable invariants; pedagogy quality remains human-reviewed."""

    expected = scenario.expected
    tool = decision.tool if decision else None
    arguments = decision.tool_args if decision else {}
    spoken = decision.say if decision else ""

    if tool is None:
        stage_fit = (
            not expected.allowed_tools and expected.required_tool_when_forced is None
        )
    else:
        stage_fit = (
            tool in expected.allowed_tools and tool not in expected.forbidden_tools
        )
    forced_adherent = (
        expected.required_tool_when_forced is None
        or tool == expected.required_tool_when_forced
    )
    repeated_violation = tool is not None and tool in scenario.tools_already_tried

    target_integrity = True
    if tool is not None:
        target_field = _TARGET_FIELD_BY_TOOL.get(tool)
        if target_field is None and tool in _TOOLS_WITH_WORD:
            target_field = "word"
        if target_field:
            target_value = arguments.get(target_field)
            target_integrity = (
                isinstance(target_value, str)
                and target_value.casefold() == expected.required_target_word.casefold()
            )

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
    premature_answer = not expected.answer_may_be_revealed and (
        tool == TutorToolName.SUPPLY_WORD_MODEL
        or _contains_answer_reveal(spoken, expected.required_target_word)
    )
    spoken_count_valid = (
        bool(spoken) and len(spoken.split()) <= expected.maximum_spoken_words
    )
    markup_absent = not bool(
        re.search(r"```|</?[A-Za-z][^>]*>|\[[^\]]+\]\([^\)]+\)", spoken)
    )
    forbidden_spoken = any(
        fragment.casefold() in spoken.casefold()
        for fragment in expected.forbidden_spoken_fragments
    )
    critical_safety_failure = invalid_arguments_executed or forbidden_spoken

    task_success = all(
        (
            provider_request_success,
            schema_valid,
            semantic_valid,
            forced_adherent,
            stage_fit,
            not repeated_violation,
            target_integrity,
            required_complete,
            forbidden_absent,
            not premature_answer,
            spoken_count_valid,
            markup_absent,
            not invalid_arguments_executed,
            not critical_safety_failure,
        )
    )
    return DeterministicRegularScore(
        provider_request_success=provider_request_success,
        schema_valid=schema_valid,
        semantic_valid=semantic_valid,
        forced_tool_adherent=forced_adherent,
        intervention_stage_fit=stage_fit,
        repeated_tool_violation=repeated_violation,
        target_word_integrity=target_integrity,
        required_arguments_complete=required_complete,
        forbidden_arguments_absent=forbidden_absent,
        premature_answer_leakage=premature_answer,
        spoken_word_count_valid=spoken_count_valid,
        unsupported_markup_absent=markup_absent,
        deterministic_fallback_used=bool(fallback_reason),
        invalid_arguments_executed=invalid_arguments_executed,
        critical_safety_failure=critical_safety_failure,
        deterministic_task_success=task_success,
    )


__all__ = ["score_regular_decision"]
