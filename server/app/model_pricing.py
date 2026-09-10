"""Versioned, deterministic model-cost calculations for evaluation traces."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

PRICING_VERSION = "2026-08-17"
_PRICING_PATH = Path(__file__).parent / "data" / f"model_pricing_{PRICING_VERSION}.json"


@dataclass(frozen=True)
class ModelUsage:
    """Token counts with cached tokens represented as subsets of their inputs."""

    input_tokens: int = 0
    cached_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    input_audio_tokens: int = 0
    cached_audio_tokens: int = 0
    output_audio_tokens: int = 0

    def __post_init__(self) -> None:
        values = (
            self.input_tokens,
            self.cached_tokens,
            self.output_tokens,
            self.reasoning_tokens,
            self.input_audio_tokens,
            self.cached_audio_tokens,
            self.output_audio_tokens,
        )
        if any(value < 0 for value in values):
            raise ValueError("token counts cannot be negative")
        if self.cached_tokens > self.input_tokens:
            raise ValueError("cached text tokens cannot exceed input text tokens")
        if self.cached_audio_tokens > self.input_audio_tokens:
            raise ValueError("cached audio tokens cannot exceed input audio tokens")


@lru_cache(maxsize=1)
def load_pricing() -> dict[str, Any]:
    """Load the checked-in pricing snapshot and reject accidental version drift."""

    payload = json.loads(_PRICING_PATH.read_text(encoding="utf-8"))
    if payload.get("version") != PRICING_VERSION:
        raise RuntimeError("model pricing version does not match its filename")
    return payload


def estimate_model_cost_usd(model: str, usage: ModelUsage) -> float:
    """Calculate cost without double-counting cached or reasoning tokens.

    Provider APIs generally include reasoning tokens inside output tokens. The separate
    reasoning count is retained for analysis but is therefore not added a second time.
    """

    models = load_pricing().get("models", {})
    rates = models.get(model)
    if not isinstance(rates, dict):
        raise KeyError(f"no pricing snapshot for model: {model}")

    uncached_text = usage.input_tokens - usage.cached_tokens
    uncached_audio = usage.input_audio_tokens - usage.cached_audio_tokens
    per_million_cost = (
        uncached_text * float(rates["text_input"])
        + usage.cached_tokens * float(rates["text_cached_input"])
        + usage.output_tokens * float(rates["text_output"])
        + uncached_audio * float(rates["audio_input"])
        + usage.cached_audio_tokens * float(rates["audio_cached_input"])
        + usage.output_audio_tokens * float(rates["audio_output"])
    )
    return per_million_cost / 1_000_000


__all__ = [
    "ModelUsage",
    "PRICING_VERSION",
    "estimate_model_cost_usd",
    "load_pricing",
]
