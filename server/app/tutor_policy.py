"""Versioned Regular-tutor policy vocabulary and age-specific speech budgets."""

from __future__ import annotations

from enum import Enum

REGULAR_TUTOR_POLICY_BASELINE = "baseline"
REGULAR_TUTOR_POLICY_CANDIDATE_V1 = "candidate_v1"
REGULAR_TUTOR_POLICY_PROMPT_V1 = "regular_tutor_policy_prompt_v1"
REGULAR_TUTOR_SCORER_V2 = "regular_tutor_scorer_v2"
REGULAR_TUTOR_SCENARIO_CONTRACT_V1 = "regular_tutor_improvement_v1"


class TutorAnswerState(str, Enum):
    """Whether the target word is still unresolved when a decision is made."""

    UNRESOLVED = "unresolved"
    RESOLVED = "resolved"


class TutorDecisionContext(str, Enum):
    """Server-owned reason for considering a Regular-tutor action."""

    STRUGGLE = "struggle"
    POST_SUCCESS = "post_success"
    COACH_PROGRESS = "coach_progress"
    DEFENSIVE_NOOP = "defensive_noop"


class TutorResponsePurpose(str, Enum):
    """Audible intent used by prompting, validation, and evaluation."""

    INSTRUCTION = "instruction"
    CONFIRMATION = "confirmation"
    NORMALIZATION = "normalization"
    TERMINAL_MODEL = "terminal_model"
    NOOP = "noop"


AUDIBLE_WORD_BUDGETS: dict[str, int] = {
    "5_6": 12,
    "7_8": 20,
    "9_plus": 30,
}

PREFERRED_INSTRUCTION_WORD_RANGES: dict[str, tuple[int, int]] = {
    "5_6": (5, 8),
    "7_8": (5, 12),
    "9_plus": (5, 20),
}


def age_band_for_age(age: int | None) -> str:
    """Map a configured child age to the canonical Regular-tutor age band."""

    if age is None:
        return "7_8"
    if age <= 6:
        return "5_6"
    if age <= 8:
        return "7_8"
    return "9_plus"


def maximum_audible_words(age_or_band: int | str | None) -> int:
    """Return the one canonical hard word budget for a tutor action."""

    band = (
        age_or_band
        if isinstance(age_or_band, str)
        else age_band_for_age(age_or_band)
    )
    try:
        return AUDIBLE_WORD_BUDGETS[band]
    except KeyError as exc:
        raise ValueError(f"unsupported tutor age band: {band}") from exc


__all__ = [
    "AUDIBLE_WORD_BUDGETS",
    "PREFERRED_INSTRUCTION_WORD_RANGES",
    "REGULAR_TUTOR_POLICY_BASELINE",
    "REGULAR_TUTOR_POLICY_CANDIDATE_V1",
    "REGULAR_TUTOR_POLICY_PROMPT_V1",
    "REGULAR_TUTOR_SCENARIO_CONTRACT_V1",
    "REGULAR_TUTOR_SCORER_V2",
    "TutorAnswerState",
    "TutorDecisionContext",
    "TutorResponsePurpose",
    "age_band_for_age",
    "maximum_audible_words",
]
