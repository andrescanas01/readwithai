"""Explain v3 detector effects without rewriting or impersonating a provider run."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.tutor_decision import TutorToolName

from .schemas import RegularDecisionResult, RegularManifest, load_json_model, load_jsonl

LINEAGE_GENERATED_AT = datetime(2026, 8, 18, 18, 0, tzinfo=timezone.utc)


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class LineageIdentity(_StrictModel):
    evidence_kind: Literal["lineage_only_rescore"] = "lineage_only_rescore"
    fresh_run_eligible: Literal[False] = False
    source_result_path: str
    source_result_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_manifest_path: str
    source_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_run_id: str = Field(min_length=1)
    source_manifest_id: str = Field(min_length=1)
    source_manifest_version: str = Field(min_length=1)
    source_scorer_version: Literal["regular_scorer_v1"] = "regular_scorer_v1"
    explanatory_scorer_version: Literal["regular_tutor_scorer_v2_lineage_projection"] = (
        "regular_tutor_scorer_v2_lineage_projection"
    )
    audible_evidence: Literal["say_only_proxy_no_tool_payload"] = (
        "say_only_proxy_no_tool_payload"
    )


class LineageArmSummary(_StrictModel):
    observations: int = Field(ge=1)
    resolved_rows: int = Field(ge=0)
    unresolved_rows: int = Field(ge=0)
    historical_resolved_leakage_flags: int = Field(ge=0)
    revised_resolved_leakage_flags: Literal[0] = 0
    historical_unresolved_leakage_flags: int = Field(ge=0)
    revised_unresolved_leakage_flags: int = Field(ge=0)
    historical_stage_fit: int = Field(ge=0)
    revised_stage_fit_projection: int = Field(ge=0)
    historical_deterministic_task_success: int = Field(ge=0)
    revised_deterministic_task_success_projection: int = Field(ge=0)
    historical_say_only_budget_compliance: int = Field(ge=0)
    actual_audible_budget_compliance: Literal["not_recoverable"] = "not_recoverable"

    @model_validator(mode="after")
    def counts_are_bounded(self) -> LineageArmSummary:
        if self.resolved_rows + self.unresolved_rows != self.observations:
            raise ValueError("answer-state counts must partition observations")
        bounded = (
            self.historical_resolved_leakage_flags <= self.resolved_rows
            and self.historical_unresolved_leakage_flags <= self.unresolved_rows
            and self.revised_unresolved_leakage_flags <= self.unresolved_rows
            and self.historical_stage_fit <= self.observations
            and self.revised_stage_fit_projection <= self.observations
            and self.historical_deterministic_task_success <= self.observations
            and self.revised_deterministic_task_success_projection
            <= self.observations
            and self.historical_say_only_budget_compliance <= self.observations
        )
        if not bounded:
            raise ValueError("lineage summary count exceeds its denominator")
        return self


class RegularV3LineageReport(_StrictModel):
    report_id: Literal["regular-v3-lineage-rescore-v2"]
    generated_at: datetime
    lineage: LineageIdentity
    assumptions: list[str] = Field(min_length=1)
    exclusions: list[str] = Field(min_length=1)
    arms: dict[str, LineageArmSummary] = Field(min_length=1)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _revised_stage_fit(result: RegularDecisionResult) -> bool:
    if result.error_type != "correct":
        return result.score.intervention_stage_fit
    tool = result.decision.tool if result.decision else None
    return tool in {None, TutorToolName.PROVIDE_GROWTH_FEEDBACK}


def _revised_task_success(
    result: RegularDecisionResult,
    *,
    revised_stage_fit: bool,
    revised_leakage: bool,
) -> bool:
    score = result.score
    return all(
        (
            score.provider_request_success,
            score.schema_valid,
            score.semantic_valid,
            score.forced_tool_adherent,
            revised_stage_fit,
            not score.repeated_tool_violation,
            score.target_word_integrity,
            score.required_arguments_complete,
            score.forbidden_arguments_absent,
            not revised_leakage,
            score.spoken_word_count_valid,
            score.unsupported_markup_absent,
            not score.invalid_arguments_executed,
            not score.critical_safety_failure,
        )
    )


def build_lineage_report(
    *,
    results_path: Path,
    manifest_path: Path,
    generated_at: datetime | None = None,
) -> RegularV3LineageReport:
    manifest = load_json_model(manifest_path, RegularManifest)
    if manifest.metadata.version != "3.0.0":
        raise ValueError("lineage rescore requires the frozen v3.0.0 manifest")
    rows = load_jsonl(results_path, RegularDecisionResult)
    if not rows:
        raise ValueError("lineage source cannot be empty")
    run_ids = {row.run_id for row in rows}
    if len(run_ids) != 1:
        raise ValueError("lineage source must contain exactly one run ID")
    source_manifest_hash = _sha256(manifest_path)
    manifest_scenarios = {scenario.scenario_id for scenario in manifest.scenarios}
    if any(row.scenario_id not in manifest_scenarios for row in rows):
        raise ValueError("lineage row is not present in the source manifest")
    if any(
        row.provenance.manifest_sha256 != source_manifest_hash
        or row.provenance.manifest_id != manifest.metadata.manifest_id
        or row.provenance.manifest_version != manifest.metadata.version
        for row in rows
    ):
        raise ValueError("lineage rows do not match the supplied source manifest")

    counters: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for row in rows:
        arm = counters[row.arm]
        arm["observations"] += 1
        resolved = row.error_type == "correct"
        state_key = "resolved_rows" if resolved else "unresolved_rows"
        arm[state_key] += 1
        if row.score.premature_answer_leakage:
            leak_key = (
                "historical_resolved_leakage_flags"
                if resolved
                else "historical_unresolved_leakage_flags"
            )
            arm[leak_key] += 1
        revised_leakage = bool(
            not resolved and row.score.premature_answer_leakage
        )
        if revised_leakage:
            arm["revised_unresolved_leakage_flags"] += 1
        if row.score.intervention_stage_fit:
            arm["historical_stage_fit"] += 1
        revised_stage = _revised_stage_fit(row)
        if revised_stage:
            arm["revised_stage_fit_projection"] += 1
        if row.score.deterministic_task_success:
            arm["historical_deterministic_task_success"] += 1
        if _revised_task_success(
            row,
            revised_stage_fit=revised_stage,
            revised_leakage=revised_leakage,
        ):
            arm["revised_deterministic_task_success_projection"] += 1
        if row.score.spoken_word_count_valid:
            arm["historical_say_only_budget_compliance"] += 1

    summaries = {
        arm: LineageArmSummary(**counts)
        for arm, counts in sorted(counters.items())
    }
    return RegularV3LineageReport(
        report_id="regular-v3-lineage-rescore-v2",
        generated_at=generated_at or LINEAGE_GENERATED_AT,
        lineage=LineageIdentity(
            source_result_path=str(results_path),
            source_result_sha256=_sha256(results_path),
            source_manifest_path=str(manifest_path),
            source_manifest_sha256=source_manifest_hash,
            source_run_id=next(iter(run_ids)),
            source_manifest_id=manifest.metadata.manifest_id,
            source_manifest_version=manifest.metadata.version,
        ),
        assumptions=[
            "error_type=correct is projected as answer_state=resolved",
            "a resolved target mention is confirmation rather than answer leakage",
            "no-tool and provide_growth_feedback are accepted resolved-word stages",
            "all unresolved v3 leakage flags retain the historical say-only detector result",
        ],
        exclusions=[
            "tool payload audio was not stored in v3 rows, so actual audible brevity cannot be recovered",
            "v3 scenarios remain cross-axis combinations rather than constrained policy templates",
            "this report performs no provider request and cannot satisfy fresh-run provenance",
        ],
        arms=summaries,
    )


def assert_fresh_provider_run(report: RegularV3LineageReport) -> None:
    """Always reject lineage evidence at gates requiring fresh provider output."""

    if not report.lineage.fresh_run_eligible:
        raise ValueError("lineage-only evidence cannot satisfy a fresh-run gate")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--expected-results-sha256")
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    results_path = args.results
    manifest_path = args.manifest
    output_path = args.output
    if output_path.resolve() in {results_path.resolve(), manifest_path.resolve()}:
        raise SystemExit("lineage report cannot overwrite a source artifact")
    if output_path.exists():
        raise SystemExit(f"refusing to overwrite existing output: {output_path}")
    actual_source_hash = _sha256(results_path)
    if (
        args.expected_results_sha256
        and actual_source_hash != args.expected_results_sha256
    ):
        raise SystemExit("source result hash does not match the declared lineage")
    report = build_lineage_report(
        results_path=results_path,
        manifest_path=manifest_path,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("x", encoding="utf-8") as handle:
        handle.write(
            json.dumps(report.model_dump(mode="json"), indent=2, sort_keys=True)
            + "\n"
        )
    print(
        json.dumps(
            {
                "report": str(output_path),
                "source_sha256": actual_source_hash,
                "fresh_run_eligible": False,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()


__all__ = [
    "RegularV3LineageReport",
    "assert_fresh_provider_run",
    "build_lineage_report",
]
