"""Provider-neutral Regular-tutor decision and semantic authorization contract."""

from __future__ import annotations

import re
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator, model_validator

from .tutor_policy import TutorResponsePurpose
from .tutor_tools import (
    TOOL_ARGUMENT_MAX_ARRAY_LENGTH,
    TOOL_ARGUMENT_MAX_STRING_LENGTH,
    TOOL_FAMILY_EXAMPLES_MAX_LENGTH,
    TUTOR_TOOLS,
)

TUTOR_DECISION_SCHEMA_VERSION = "tutor_decision_v1"
MAX_SPOKEN_WORDS = 40
# Back-compatible exports; canonical values live beside the shared tool schemas.
MAX_ARGUMENT_STRING_LENGTH = TOOL_ARGUMENT_MAX_STRING_LENGTH
MAX_ARGUMENT_ARRAY_LENGTH = TOOL_ARGUMENT_MAX_ARRAY_LENGTH


class TutorToolName(str, Enum):
    CUE_VISUAL_ATTENTION = "cue_visual_attention"
    PROMPT_DECODING_STRATEGY = "prompt_decoding_strategy"
    TEACH_BY_ANALOGY = "teach_by_analogy"
    TEACH_WORD_FAMILY = "teach_word_family"
    ROUTINE_MORPHEME_BREAKDOWN = "routine_morpheme_breakdown"
    PROMPT_PHONETIC_SOUND = "prompt_phonetic_sound"
    MODEL_BLENDING_ASSIST = "model_blending_assist"
    PLAY_WORD_AUDIO_SLOW = "play_word_audio_slow"
    NORMALIZE_STRUGGLE = "normalize_struggle"
    CONTRAST_MINIMAL_PAIRS = "contrast_minimal_pairs"
    SUPPLY_WORD_MODEL = "supply_word_model"
    ROUTINE_ORTHOGRAPHIC_MAPPING = "routine_orthographic_mapping"
    ROUTINE_WORD_CHAINING = "routine_word_chaining"
    ROUTINE_MULTISYLLABIC_BREAKDOWN = "routine_multisyllabic_breakdown"
    PROVIDE_GROWTH_FEEDBACK = "provide_growth_feedback"
    DEFINE_WORD = "define_word"


class TutorDecision(BaseModel):
    """The only model output shape accepted by Regular-tutor orchestration."""

    model_config = ConfigDict(extra="forbid")

    say: str = Field(min_length=1, max_length=500)
    tool: TutorToolName | None = None
    tool_args: dict[str, JsonValue] = Field(default_factory=dict)

    @field_validator("say")
    @classmethod
    def validate_spoken_text(cls, value: str) -> str:
        normalized = " ".join(value.split())
        if len(normalized.split()) > MAX_SPOKEN_WORDS:
            raise ValueError(f"say must contain at most {MAX_SPOKEN_WORDS} words")
        if re.search(r"```|<\/?[A-Za-z][^>]*>|\[[^\]]+\]\([^\)]+\)", normalized):
            raise ValueError("say contains unsupported markup")
        return normalized

    @model_validator(mode="after")
    def validate_tool_pair(self) -> TutorDecision:
        if self.tool is None and self.tool_args:
            raise ValueError("tool_args must be empty when tool is null")
        return self


class TutorDecisionRequest(BaseModel):
    """Normalized stateless input shared by every provider adapter."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    system_prompt: str
    user_prompt: str
    target_word: str = Field(min_length=1, max_length=80)
    forced_tool: TutorToolName | None = None
    allowed_tools: tuple[TutorToolName, ...] = ()
    fixed_tool_args: dict[str, JsonValue] = Field(default_factory=dict)
    maximum_spoken_words: int = Field(default=MAX_SPOKEN_WORDS, ge=1, le=MAX_SPOKEN_WORDS)
    response_purpose: TutorResponsePurpose = TutorResponsePurpose.INSTRUCTION
    policy_version: str = "baseline"
    safety_identifier: str | None = None
    schema_version: str = TUTOR_DECISION_SCHEMA_VERSION

    @model_validator(mode="after")
    def policy_constraints_are_coherent(self) -> "TutorDecisionRequest":
        if len(self.allowed_tools) != len(set(self.allowed_tools)):
            raise ValueError("allowed_tools must be unique")
        if self.forced_tool is not None and (
            self.allowed_tools and self.forced_tool not in self.allowed_tools
        ):
            raise ValueError("forced_tool must belong to allowed_tools")
        if self.fixed_tool_args and self.forced_tool is None:
            raise ValueError("fixed_tool_args require forced_tool")
        return self


class TutorDecisionSemanticError(ValueError):
    """A syntactically valid decision that is not safe to execute."""


_TOOL_SCHEMAS = {tool["name"]: tool for tool in TUTOR_TOOLS}
_TARGET_FIELD_BY_TOOL = {
    "teach_by_analogy": "target_word",
    "teach_word_family": "target_word",
    "contrast_minimal_pairs": "target_word",
    "routine_word_chaining": "start_word",
}


def _matches_json_type(value: Any, expected: str) -> bool:
    if expected == "string":
        return isinstance(value, str)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "array":
        return isinstance(value, list)
    if expected == "object":
        return isinstance(value, dict)
    return False


def _validate_argument(name: str, value: Any, definition: dict[str, Any]) -> None:
    expected = str(definition.get("type", ""))
    if not _matches_json_type(value, expected):
        raise TutorDecisionSemanticError(f"argument {name} must be {expected}")
    if isinstance(value, str):
        if not value.strip() and definition.get("required"):
            raise TutorDecisionSemanticError(f"argument {name} must be non-empty")
        if len(value) > TOOL_ARGUMENT_MAX_STRING_LENGTH:
            raise TutorDecisionSemanticError(f"argument {name} is too long")
    if isinstance(value, list):
        limit = (
            TOOL_FAMILY_EXAMPLES_MAX_LENGTH
            if name == "family_examples"
            else TOOL_ARGUMENT_MAX_ARRAY_LENGTH
        )
        if len(value) > limit:
            raise TutorDecisionSemanticError(f"argument {name} has too many items")
        item_schema = definition.get("items", {})
        item_type = item_schema.get("type") if isinstance(item_schema, dict) else None
        if item_type and any(not _matches_json_type(item, item_type) for item in value):
            raise TutorDecisionSemanticError(f"argument {name} contains an invalid item")
    enum_values = definition.get("enum")
    if enum_values and value not in enum_values:
        raise TutorDecisionSemanticError(f"argument {name} is outside its enum")
    if name == "speed" and not 0.5 <= float(value) <= 1.0:
        raise TutorDecisionSemanticError("speed must be between 0.5 and 1.0")
    if name == "sounds_count" and not 1 <= int(value) <= 20:
        raise TutorDecisionSemanticError("sounds_count must be between 1 and 20")


def validate_tutor_decision(
    decision: TutorDecision,
    request: TutorDecisionRequest,
) -> TutorDecision:
    """Authorize tool arguments against the canonical registry and target word."""

    if request.forced_tool is not None and decision.tool != request.forced_tool:
        raise TutorDecisionSemanticError("decision did not follow the forced tool")
    if request.allowed_tools and (
        decision.tool is not None and decision.tool not in request.allowed_tools
    ):
        raise TutorDecisionSemanticError("decision selected a tool outside the allowed set")
    if len(decision.say.split()) > request.maximum_spoken_words:
        raise TutorDecisionSemanticError("decision exceeds the audible word budget")
    if decision.tool is None:
        return decision

    tool_name = decision.tool.value
    tool_schema = _TOOL_SCHEMAS.get(tool_name)
    if tool_schema is None:
        raise TutorDecisionSemanticError("unknown tool")
    definitions = tool_schema.get("parameters", {})
    if not isinstance(definitions, dict):
        raise TutorDecisionSemanticError("tool schema is invalid")

    args = dict(decision.tool_args)
    for argument_name, fixed_value in request.fixed_tool_args.items():
        if argument_name in args and args[argument_name] != fixed_value:
            raise TutorDecisionSemanticError(
                f"decision changed server-owned argument: {argument_name}"
            )
        args[argument_name] = fixed_value
    target_field = _TARGET_FIELD_BY_TOOL.get(tool_name, "word" if "word" in definitions else None)
    if target_field:
        supplied_target = args.get(target_field)
        if supplied_target is not None and str(supplied_target).casefold() != request.target_word.casefold():
            raise TutorDecisionSemanticError("tool attempted to redirect the target word")
        args[target_field] = request.target_word

    unknown = set(args) - set(definitions)
    if unknown:
        raise TutorDecisionSemanticError(f"unknown tool arguments: {sorted(unknown)}")
    for argument_name, definition in definitions.items():
        if not isinstance(definition, dict):
            raise TutorDecisionSemanticError("tool argument schema is invalid")
        if definition.get("required") and argument_name not in args:
            raise TutorDecisionSemanticError(f"missing required argument: {argument_name}")
        if argument_name in args:
            _validate_argument(argument_name, args[argument_name], definition)

    return decision.model_copy(update={"tool_args": args})


def validate_tutor_tool_arguments(
    tool_name: str,
    tool_args: dict[str, Any],
    *,
    target_word: str,
) -> dict[str, Any]:
    """Authorize a Realtime tool call through the same canonical Regular pipeline."""

    try:
        tool = TutorToolName(tool_name)
    except ValueError as exc:
        raise TutorDecisionSemanticError("unknown tool") from exc
    request = TutorDecisionRequest(
        system_prompt="realtime semantic authorization",
        user_prompt="realtime semantic authorization",
        target_word=target_word,
    )
    decision = TutorDecision(
        say="Continue with this reading step.",
        tool=tool,
        tool_args=tool_args,
    )
    return dict(validate_tutor_decision(decision, request).tool_args)


def _fallback_args(tool: TutorToolName, word: str) -> dict[str, Any]:
    letters = [character for character in word if character.isalpha()][
        :TOOL_ARGUMENT_MAX_ARRAY_LENGTH
    ]
    values: dict[TutorToolName, dict[str, Any]] = {
        TutorToolName.CUE_VISUAL_ATTENTION: {"word": word, "style": "pulse", "display_word_large": True},
        TutorToolName.PROMPT_DECODING_STRATEGY: {
            "word": word,
            "strategy": "consonant_blend",
            "explanation": "Look at the letters and say each sound, then blend them.",
        },
        TutorToolName.TEACH_BY_ANALOGY: {
            "target_word": word,
            "known_word": "map" if word.casefold() == "cat" else "cat",
            "shared_pattern": word[-2:] if len(word) > 1 else word,
            "explanation": "Notice the matching letters and sounds.",
        },
        TutorToolName.TEACH_WORD_FAMILY: {
            "target_word": word,
            "family_pattern": word[-2:] if len(word) > 1 else word,
            "family_examples": ["map" if word.casefold() == "cat" else "cat"],
        },
        TutorToolName.ROUTINE_MORPHEME_BREAKDOWN: {
            "word": word,
            "root": word[: max(1, len(word) // 2)],
        },
        TutorToolName.PROMPT_PHONETIC_SOUND: {
            "word": word,
            "grapheme": word[:1],
            "say_this": "Say the first sound, then try the word.",
        },
        TutorToolName.MODEL_BLENDING_ASSIST: {"word": word, "segments": letters or [word]},
        TutorToolName.PLAY_WORD_AUDIO_SLOW: {"word": word, "speed": 0.75},
        TutorToolName.NORMALIZE_STRUGGLE: {"word": word, "message": "That is a tricky word. We can do it together."},
        TutorToolName.CONTRAST_MINIMAL_PAIRS: {"target_word": word, "confusable_word": word},
        TutorToolName.SUPPLY_WORD_MODEL: {"word": word},
        TutorToolName.ROUTINE_ORTHOGRAPHIC_MAPPING: {"word": word, "sounds_count": max(1, len(letters))},
        TutorToolName.ROUTINE_WORD_CHAINING: {"start_word": word},
        TutorToolName.ROUTINE_MULTISYLLABIC_BREAKDOWN: {"word": word, "parts": [word]},
        TutorToolName.PROVIDE_GROWTH_FEEDBACK: {"message": "You kept trying a helpful reading strategy."},
        TutorToolName.DEFINE_WORD: {"word": word},
    }
    return values[tool]


def deterministic_fallback(request: TutorDecisionRequest) -> TutorDecision:
    """Build a fully server-owned fallback; no partial model arguments survive."""

    tool = (
        request.forced_tool
        or (request.allowed_tools[0] if request.allowed_tools else None)
        or TutorToolName.CUE_VISUAL_ATTENTION
    )
    say = (
        "Let's try this step together."
        if request.forced_tool
        else "Let's look closely at the word and try again."
    )
    fallback_args = _fallback_args(tool, request.target_word)
    fallback_args.update(request.fixed_tool_args)
    fallback = TutorDecision(say=say, tool=tool, tool_args=fallback_args)
    return validate_tutor_decision(fallback, request)


__all__ = [
    "MAX_SPOKEN_WORDS",
    "TUTOR_DECISION_SCHEMA_VERSION",
    "TutorDecision",
    "TutorDecisionRequest",
    "TutorDecisionSemanticError",
    "TutorToolName",
    "deterministic_fallback",
    "validate_tutor_decision",
    "validate_tutor_tool_arguments",
]
