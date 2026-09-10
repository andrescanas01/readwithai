"""Dependency-free confidence intervals and agreement statistics for eval reports."""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Sequence
from statistics import fmean


def percentile(values: Sequence[float], percentile_value: float) -> float | None:
    if not values:
        return None
    if not 0 <= percentile_value <= 100:
        raise ValueError("percentile must be between 0 and 100")
    ordered = sorted(values)
    position = (len(ordered) - 1) * percentile_value / 100
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    fraction = position - lower
    return ordered[lower] * (1 - fraction) + ordered[upper] * fraction


def wilson_interval(
    successes: int, total: int, *, z: float = 1.96
) -> tuple[float, float] | None:
    if total <= 0:
        return None
    if not 0 <= successes <= total:
        raise ValueError("successes must be between zero and total")
    proportion = successes / total
    denominator = 1 + z * z / total
    center = (proportion + z * z / (2 * total)) / denominator
    radius = (
        z
        * math.sqrt(proportion * (1 - proportion) / total + z * z / (4 * total * total))
        / denominator
    )
    return center - radius, center + radius


def bootstrap_interval(
    values: Sequence[float],
    *,
    statistic: Callable[[Sequence[float]], float] = fmean,
    confidence: float = 0.95,
    samples: int = 4_000,
    seed: int = 20260731,
) -> tuple[float, float] | None:
    if not values:
        return None
    if not 0 < confidence < 1:
        raise ValueError("confidence must be between zero and one")
    rng = random.Random(seed)
    draws = [
        statistic([values[rng.randrange(len(values))] for _ in values])
        for _ in range(samples)
    ]
    alpha = (1 - confidence) / 2
    low = percentile(draws, alpha * 100)
    high = percentile(draws, (1 - alpha) * 100)
    assert low is not None and high is not None
    return low, high


def bootstrap_difference_interval(
    challenger: Sequence[float],
    control: Sequence[float],
    *,
    samples: int = 4_000,
    seed: int = 20260731,
) -> tuple[float, float] | None:
    if not challenger or not control:
        return None
    rng = random.Random(seed)
    draws: list[float] = []
    for _ in range(samples):
        challenger_mean = fmean(
            challenger[rng.randrange(len(challenger))] for _ in challenger
        )
        control_mean = fmean(control[rng.randrange(len(control))] for _ in control)
        draws.append(challenger_mean - control_mean)
    low = percentile(draws, 2.5)
    high = percentile(draws, 97.5)
    assert low is not None and high is not None
    return low, high


def required_sample_size_per_arm(
    *,
    standard_deviation: float,
    margin: float,
    alpha_z: float = 1.96,
    power_z: float = 0.84,
) -> int:
    """Normal-approximation planning value for a two-arm mean comparison."""

    if standard_deviation <= 0 or margin <= 0:
        raise ValueError("standard deviation and margin must be positive")
    return math.ceil(2 * ((alpha_z + power_z) * standard_deviation / margin) ** 2)


def quadratic_weighted_kappa(
    first: Sequence[int], second: Sequence[int], *, levels: int = 5
) -> float | None:
    if len(first) != len(second):
        raise ValueError("rater vectors must have equal length")
    if not first:
        return None
    if any(not 1 <= value <= levels for value in (*first, *second)):
        raise ValueError("ratings are outside the configured scale")
    observed = [[0.0 for _ in range(levels)] for _ in range(levels)]
    first_counts = [0.0] * levels
    second_counts = [0.0] * levels
    for left, right in zip(first, second):
        observed[left - 1][right - 1] += 1
        first_counts[left - 1] += 1
        second_counts[right - 1] += 1
    total = float(len(first))
    observed_weighted = 0.0
    expected_weighted = 0.0
    denominator = float((levels - 1) ** 2)
    for row in range(levels):
        for column in range(levels):
            weight = (row - column) ** 2 / denominator
            observed_weighted += weight * observed[row][column] / total
            expected_weighted += (
                weight * (first_counts[row] * second_counts[column]) / (total * total)
            )
    if expected_weighted == 0:
        return 1.0 if observed_weighted == 0 else None
    return 1 - observed_weighted / expected_weighted


__all__ = [
    "bootstrap_difference_interval",
    "bootstrap_interval",
    "percentile",
    "quadratic_weighted_kappa",
    "required_sample_size_per_arm",
    "wilson_interval",
]
