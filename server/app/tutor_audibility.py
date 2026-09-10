"""Project the exact text a child will hear from a Regular-tutor response."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Any


class AudibleSource(str, Enum):
    MODEL_SAY = "model_say"
    TOOL_AUDIO = "tool_audio"
    SILENT = "silent"


@dataclass(frozen=True)
class AudibleAction:
    """Content-free shape plus exact synthetic text used for delivery validation."""

    segments: tuple[str, ...]
    source: AudibleSource

    @property
    def word_count(self) -> int:
        return sum(count_spoken_words(segment) for segment in self.segments)

    @property
    def segment_count(self) -> int:
        return len(self.segments)


def count_spoken_words(text: str) -> int:
    """Count pronounceable tokens consistently across runtime and evaluation."""

    return len(re.findall(r"[A-Za-z0-9]+(?:['’][A-Za-z0-9]+)?", text))


_AMBIGUOUS_FUNCTION_WORDS = frozenset(
    {"a", "i", "said", "the", "they", "was", "you"}
)


def audible_action_reveals_target(
    action: AudibleAction,
    target_word: str,
) -> bool:
    """Return whether delivered text explicitly supplies the target answer."""

    escaped = re.escape(target_word)
    boundary = rf"(?<![A-Za-z]){escaped}(?![A-Za-z])"
    normalized_target = " ".join(target_word.split()).casefold()
    for segment in action.segments:
        normalized_segment = " ".join(segment.split())
        if normalized_segment.casefold() == normalized_target:
            return True
        if not re.search(boundary, segment, flags=re.IGNORECASE):
            continue
        if target_word.casefold() not in _AMBIGUOUS_FUNCTION_WORDS:
            return True
        patterns = (
            rf"[\"'“‘]{escaped}[\"'”’]",
            rf"\b(?:answer|word)\s+(?:is\s+)?{escaped}(?![A-Za-z])",
            rf"\b(?:it\s+is|say|read)\s+{escaped}(?![A-Za-z])",
        )
        if any(re.search(pattern, segment, flags=re.IGNORECASE) for pattern in patterns):
            return True
    return False


def audible_action_from_payload(
    *,
    model_say: str,
    tool_payload: dict[str, Any] | None,
) -> AudibleAction:
    """Mirror ``TutorResponse.payload`` audio precedence without inspecting audio bytes."""

    sequence: list[Any] = []
    if isinstance(tool_payload, dict):
        audio = tool_payload.get("audio")
        if isinstance(audio, dict):
            raw_sequence = audio.get("sequence")
            if isinstance(raw_sequence, list):
                sequence = raw_sequence

    tool_segments = tuple(
        normalized
        for item in sequence
        if isinstance(item, dict)
        and isinstance(item.get("text"), str)
        and (normalized := " ".join(item["text"].split()))
    )
    if tool_segments:
        return AudibleAction(tool_segments, AudibleSource.TOOL_AUDIO)

    normalized_say = " ".join(model_say.split())
    if normalized_say:
        return AudibleAction((normalized_say,), AudibleSource.MODEL_SAY)
    return AudibleAction((), AudibleSource.SILENT)


__all__ = [
    "AudibleAction",
    "AudibleSource",
    "audible_action_reveals_target",
    "audible_action_from_payload",
    "count_spoken_words",
]
