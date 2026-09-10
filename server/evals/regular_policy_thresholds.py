"""Typed KPI contract for the Regular-tutor policy improvement experiment."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class NumericGate(_StrictModel):
    operator: Literal["gte", "lte", "eq"]
    value: float

    def accepts(self, observed: float) -> bool:
        if self.operator == "gte":
            return observed >= self.value
        if self.operator == "lte":
            return observed <= self.value
        return observed == self.value


class MetricFixture(_StrictModel):
    observed: float
    expected_target_pass: bool


class PolicyMetricDefinition(_StrictModel):
    description: str = Field(min_length=1)
    unit: Literal[
        "rate",
        "percentage_points",
        "count",
        "milliseconds",
        "tokens",
        "usd",
        "kappa",
    ]
    numerator: str = Field(min_length=1)
    denominator: str = Field(min_length=1)
    exclusions: str = Field(min_length=1)
    target: NumericGate
    stop_guardrails: list[NumericGate] = Field(min_length=1)
    pass_fixture: MetricFixture
    fail_fixture: MetricFixture

    @model_validator(mode="after")
    def fixtures_prove_both_outcomes(self) -> PolicyMetricDefinition:
        if not self.pass_fixture.expected_target_pass:
            raise ValueError("pass fixture must expect target success")
        if self.fail_fixture.expected_target_pass:
            raise ValueError("fail fixture must expect target failure")
        if not self.target.accepts(self.pass_fixture.observed):
            raise ValueError("pass fixture does not satisfy the target")
        if self.target.accepts(self.fail_fixture.observed):
            raise ValueError("fail fixture unexpectedly satisfies the target")
        return self


class RegularPolicyThresholdContract(_StrictModel):
    contract_id: Literal["regular-tutor-policy-thresholds-v1"]
    version: Literal["1.0.0"]
    scenario_contract_version: str = Field(min_length=1)
    scorer_version: str = Field(min_length=1)
    canonical_audible_budget_source: Literal["canonical_age_band_v1"]
    metrics: dict[str, PolicyMetricDefinition] = Field(min_length=1)


def load_regular_policy_thresholds(
    path: Path,
) -> RegularPolicyThresholdContract:
    return RegularPolicyThresholdContract.model_validate_json(
        path.read_text(encoding="utf-8")
    )


__all__ = [
    "MetricFixture",
    "NumericGate",
    "PolicyMetricDefinition",
    "RegularPolicyThresholdContract",
    "load_regular_policy_thresholds",
]
