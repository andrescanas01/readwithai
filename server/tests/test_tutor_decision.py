"""Typed TutorDecision and canonical tool-semantic tests."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from app.tutor_decision import (
    MAX_ARGUMENT_ARRAY_LENGTH,
    TutorDecision,
    TutorDecisionRequest,
    TutorDecisionSemanticError,
    TutorToolName,
    deterministic_fallback,
    validate_tutor_decision,
)
from app.tutor_tools import TUTOR_TOOLS, build_tutor_decision_tool_catalog


def _request(forced: TutorToolName | None = None) -> TutorDecisionRequest:
    return TutorDecisionRequest(
        system_prompt="system",
        user_prompt="user",
        target_word="ship",
        forced_tool=forced,
    )


def test_valid_no_tool_decision() -> None:
    decision = TutorDecision(say="Try that sound once more.")
    assert validate_tutor_decision(decision, _request()) == decision


def test_model_prompt_catalog_is_derived_from_every_canonical_tool_schema() -> None:
    catalog = json.loads(build_tutor_decision_tool_catalog())

    assert [entry["name"] for entry in catalog] == [
        tool["name"] for tool in TUTOR_TOOLS
    ]
    by_name = {entry["name"]: entry for entry in catalog}
    strategy = by_name["prompt_decoding_strategy"]["arguments"]["strategy"]
    assert strategy == {
        "allowed_values": [
            "silent_e",
            "vowel_team",
            "r_controlled",
            "consonant_blend",
            "digraph",
            "syllable_division",
            "compound_word",
            "schwa_vowel",
        ],
        "required": True,
        "type": "string",
    }
    assert "digraph_spotlight" not in build_tutor_decision_tool_catalog()


def test_policy_prompt_catalog_contains_only_the_server_authorized_subset() -> None:
    catalog = json.loads(
        build_tutor_decision_tool_catalog(
            [
                TutorToolName.PROMPT_DECODING_STRATEGY.value,
                TutorToolName.PROMPT_PHONETIC_SOUND.value,
            ]
        )
    )

    assert [entry["name"] for entry in catalog] == [
        TutorToolName.PROMPT_DECODING_STRATEGY.value,
        TutorToolName.PROMPT_PHONETIC_SOUND.value,
    ]
    with pytest.raises(ValueError, match="unknown tutor tools"):
        build_tutor_decision_tool_catalog(["invented_tool"])


def test_target_word_is_injected_for_valid_tool() -> None:
    decision = TutorDecision(
        say="Look at the first sound.",
        tool=TutorToolName.PROMPT_PHONETIC_SOUND,
        tool_args={"grapheme": "sh", "say_this": "Say shh."},
    )
    validated = validate_tutor_decision(decision, _request())
    assert validated.tool_args["word"] == "ship"


@pytest.mark.parametrize("tool_name", list(TutorToolName))
def test_every_forced_tool_has_a_semantically_valid_fallback(
    tool_name: TutorToolName,
) -> None:
    request = _request(tool_name)
    fallback = deterministic_fallback(request)
    assert fallback.tool == tool_name
    assert validate_tutor_decision(fallback, request) == fallback


@pytest.mark.parametrize(
    "payload",
    [
        {"tool": None, "tool_args": {}},
        {"say": "Okay", "tool": "not_a_tool", "tool_args": {}},
        {"say": "Okay", "tool": None, "tool_args": {"unexpected": True}},
        {"say": "<b>Try this</b>", "tool": None, "tool_args": {}},
        {"say": "word " * 50, "tool": None, "tool_args": {}},
    ],
)
def test_top_level_schema_rejects_invalid_output(payload: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        TutorDecision.model_validate(payload)


@pytest.mark.parametrize(
    "decision",
    [
        TutorDecision(
            say="Try it.",
            tool=TutorToolName.CUE_VISUAL_ATTENTION,
            tool_args={"style": "bounce"},
        ),
        TutorDecision(
            say="Try it.",
            tool=TutorToolName.MODEL_BLENDING_ASSIST,
            tool_args={"segments": "s-h-i-p"},
        ),
        TutorDecision(
            say="Try it.",
            tool=TutorToolName.MODEL_BLENDING_ASSIST,
            tool_args={"segments": ["s"] * (MAX_ARGUMENT_ARRAY_LENGTH + 1)},
        ),
        TutorDecision(
            say="Try it.",
            tool=TutorToolName.CUE_VISUAL_ATTENTION,
            tool_args={"unexpected": "value"},
        ),
        TutorDecision(
            say="Try it.",
            tool=TutorToolName.TEACH_BY_ANALOGY,
            tool_args={
                "target_word": "another",
                "known_word": "chip",
                "shared_pattern": "-ip",
                "explanation": "They share a pattern.",
            },
        ),
    ],
)
def test_semantic_validator_rejects_invalid_tool_arguments(
    decision: TutorDecision,
) -> None:
    with pytest.raises(TutorDecisionSemanticError):
        validate_tutor_decision(decision, _request())


def test_forced_tool_mismatch_is_rejected() -> None:
    decision = TutorDecision(
        say="Look here.",
        tool=TutorToolName.CUE_VISUAL_ATTENTION,
        tool_args={},
    )
    with pytest.raises(TutorDecisionSemanticError):
        validate_tutor_decision(decision, _request(TutorToolName.MODEL_BLENDING_ASSIST))


@pytest.mark.parametrize("maximum", [12, 20, 30])
@pytest.mark.parametrize("delta", [-1, 0, 1])
def test_age_budget_boundary_is_enforced_before_tool_execution(
    maximum: int,
    delta: int,
) -> None:
    request = TutorDecisionRequest(
        system_prompt="system",
        user_prompt="user",
        target_word="ship",
        maximum_spoken_words=maximum,
    )
    decision = TutorDecision(say=" ".join(["word"] * (maximum + delta)))

    if delta <= 0:
        assert validate_tutor_decision(decision, request) == decision
    else:
        with pytest.raises(TutorDecisionSemanticError, match="audible word budget"):
            validate_tutor_decision(decision, request)


def test_server_owned_arguments_cannot_be_changed_by_provider() -> None:
    request = TutorDecisionRequest(
        system_prompt="system",
        user_prompt="user",
        target_word="ship",
        forced_tool=TutorToolName.CUE_VISUAL_ATTENTION,
        allowed_tools=(TutorToolName.CUE_VISUAL_ATTENTION,),
        fixed_tool_args={
            "word": "ship",
            "style": "pulse",
            "display_word_large": True,
        },
    )
    changed = TutorDecision(
        say="Look closely.",
        tool=TutorToolName.CUE_VISUAL_ATTENTION,
        tool_args={"style": "highlight"},
    )

    with pytest.raises(TutorDecisionSemanticError, match="server-owned argument"):
        validate_tutor_decision(changed, request)

    omitted = TutorDecision(
        say="Look closely.",
        tool=TutorToolName.CUE_VISUAL_ATTENTION,
        tool_args={},
    )
    validated = validate_tutor_decision(omitted, request)
    assert validated.tool_args == request.fixed_tool_args


def test_decision_outside_bounded_allowed_set_is_rejected() -> None:
    request = TutorDecisionRequest(
        system_prompt="system",
        user_prompt="user",
        target_word="ship",
        allowed_tools=(TutorToolName.PROMPT_PHONETIC_SOUND,),
    )
    decision = TutorDecision(
        say="Look closely.",
        tool=TutorToolName.CUE_VISUAL_ATTENTION,
        tool_args={"word": "ship"},
    )

    with pytest.raises(TutorDecisionSemanticError, match="outside the allowed set"):
        validate_tutor_decision(decision, request)
