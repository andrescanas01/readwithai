"""Validate or explicitly execute the frozen Phase 3/4 Regular-tutor benchmark."""

from __future__ import annotations

import argparse
import asyncio
import fcntl
import hashlib
import json
import math
import os
import random
import sys
import time
import uuid
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable, Literal, TextIO

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.azure_pronunciation import PhonemeResult, WordAssessment
from app.config import Settings, get_settings
from app.model_pricing import PRICING_VERSION, estimate_model_cost_usd
from app.model_routing import TutorModelRoute
from app.tutor import TutorAgent, TutorResponse
from app.tutor_audibility import AudibleAction, AudibleSource, audible_action_from_payload
from app.tutor_controller import (
    RegularTutorPolicyDecision,
    TutorSessionMemory,
    choose_regular_tutor_policy,
)
from app.tutor_decision import (
    TutorDecision,
    TutorDecisionRequest,
    TutorToolName,
    deterministic_fallback,
)
from app.tutor_policy import (
    REGULAR_TUTOR_POLICY_BASELINE,
    REGULAR_TUTOR_POLICY_CANDIDATE_V1,
)
from app.tutor_providers import (
    REGULAR_PROVIDER_REQUEST_CONTRACT_VERSION,
    TutorProviderObservation,
    TutorProviderRegistry,
    provider_sdk_version,
)

from .regular_scorer import score_regular_decision
from .regular_scorer_v2 import score_regular_policy_decision
from .policy_label_review import (
    DEFAULT_POLICY_LABEL_PACKET,
    PolicyLabelReviewSummary,
    verify_policy_label_evidence,
)
from .schemas import (
    DataUseRecord,
    EvaluationProvenance,
    PolicyLabelReviewAssignment,
    PolicyLabelReviewScore,
    RegularDecisionResult,
    RegularManifest,
    RegularScenario,
    ReviewContext,
    UsageObservation,
    build_evaluation_provenance,
    load_json_model,
    load_jsonl,
)

DEFAULT_MANIFEST = Path(__file__).parent / "manifests" / "regular_tutor_v3.json"
PHASE0_REFERENCE_COST_PER_ATTEMPT_USD = 0.0038983
PHASE6_MAX_EXTERNAL_COST_USD = 12.0
ARM_ROUTES = {
    "gemini_3_7_control": TutorModelRoute(
        provider="gemini_interactions",
        model="gemini-3.7-flash",
        reasoning_or_thinking_level="medium",
        experiment_arm="gemini_3_7_control",
    ),
    "luna_low": TutorModelRoute(
        provider="openai_responses",
        model="gpt-5.6-luna",
        reasoning_or_thinking_level="low",
        experiment_arm="luna_low",
    ),
    "flash_lite_minimal": TutorModelRoute(
        provider="gemini_interactions",
        model="gemini-3.5-flash-lite",
        reasoning_or_thinking_level="minimal",
        experiment_arm="flash_lite_minimal",
    ),
    "luna_medium_rescue": TutorModelRoute(
        provider="openai_responses",
        model="gpt-5.6-luna",
        reasoning_or_thinking_level="medium",
        experiment_arm="luna_medium_rescue",
    ),
    "flash_lite_low_rescue": TutorModelRoute(
        provider="gemini_interactions",
        model="gemini-3.5-flash-lite",
        reasoning_or_thinking_level="low",
        experiment_arm="flash_lite_low_rescue",
    ),
    "historical_openai_rollback": TutorModelRoute(
        provider="openai_chat",
        model="gpt-4o-mini",
        reasoning_or_thinking_level="low",
        experiment_arm="historical_openai_rollback",
    ),
    "policy_baseline": TutorModelRoute(
        provider="gemini_interactions",
        model="gemini-3.7-flash",
        reasoning_or_thinking_level="medium",
        experiment_arm="policy_baseline",
    ),
    "policy_candidate_v1": TutorModelRoute(
        provider="gemini_interactions",
        model="gemini-3.7-flash",
        reasoning_or_thinking_level="medium",
        experiment_arm="policy_candidate_v1",
    ),
}
OPTIONAL_POLICY_EFFICIENCY_ROUTE = TutorModelRoute(
    provider="gemini_interactions",
    model="gemini-3.7-flash",
    reasoning_or_thinking_level="low",
    experiment_arm="policy_candidate_gemini_low",
)
PRODUCT_DEFAULT_ARMS = frozenset(
    {"gemini_3_7_control", "luna_low", "flash_lite_minimal"}
)
DECLARED_RESCUE_ROUNDS = frozenset(
    {
        frozenset({"gemini_3_7_control", "luna_medium_rescue"}),
        frozenset({"gemini_3_7_control", "flash_lite_low_rescue"}),
        frozenset(
            {
                "gemini_3_7_control",
                "luna_medium_rescue",
                "flash_lite_low_rescue",
            }
        ),
    }
)


def _assert_declared_arm_round(
    arms: list[str],
    manifest: RegularManifest | None = None,
) -> None:
    selected = frozenset(arms)
    if len(selected) != len(arms):
        raise RuntimeError("evaluation arms cannot contain duplicates")
    if manifest is not None and manifest.metadata.scorer_version == "regular_tutor_scorer_v2":
        declared = frozenset(manifest.arms)
        if not selected or not selected.issubset(declared):
            raise RuntimeError(
                "policy evaluation arms must be a non-empty subset of the manifest arms"
            )
        if len(selected) > 1 and selected != declared:
            raise RuntimeError(
                "matched policy comparisons must include the exact declared primary arms"
            )
        return
    if (
        selected != PRODUCT_DEFAULT_ARMS
        and selected not in DECLARED_RESCUE_ROUNDS
        and selected != {"gemini_3_7_control"}
    ):
        raise RuntimeError(
            "arms must be the product-default round, a declared rescue round, "
            "or the Phase 3 Gemini-only control"
        )


class _NoAudioService:
    async def speak_base64(self, text: str) -> str:
        del text
        return "evaluation-audio"


class _DeterministicFixtureProvider:
    async def decide(
        self,
        request: TutorDecisionRequest,
        route: TutorModelRoute,
        *,
        observation: TutorProviderObservation | None = None,
    ) -> TutorDecision:
        if observation:
            observation.start()
            observation.attempts = 1
            observation.provider_sdk_version = "deterministic-fixture"
            observation.finish(status="ok")
        del route
        return deterministic_fallback(request)


class _DeterministicFixtureRegistry:
    def __init__(self) -> None:
        self.provider = _DeterministicFixtureProvider()

    def get(self, provider: str) -> _DeterministicFixtureProvider:
        del provider
        return self.provider

    async def aclose(self) -> None:
        return None


@dataclass(frozen=True)
class _WorkItem:
    scenario: RegularScenario
    arm: str
    replicate: int


class _CheckpointRoute(BaseModel):
    """Frozen provider route stored in a resumable run contract."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    provider: str = Field(min_length=1, max_length=160)
    model: str = Field(min_length=1, max_length=160)
    reasoning_or_thinking_level: str = Field(min_length=1, max_length=80)
    policy_version: str = Field(default="", max_length=160)
    prompt_version: str = Field(default="", max_length=160)
    provider_sdk_version: str = Field(min_length=1, max_length=160)


class _CheckpointContract(BaseModel):
    """Content-free identity of one exact Regular evaluation matrix."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    format_version: Literal["regular-eval-checkpoint-v2"] = (
        "regular-eval-checkpoint-v2"
    )
    run_id: str = Field(min_length=1, max_length=160)
    provenance: EvaluationProvenance
    arms: list[str] = Field(min_length=1)
    selected_routes: dict[str, _CheckpointRoute]
    scenario_ids: list[str] = Field(min_length=1)
    replicates: int = Field(ge=1)
    expected_observations: int = Field(ge=1)
    pricing_version: str = Field(min_length=1, max_length=160)
    provider_request_contract_version: str = Field(min_length=1, max_length=160)

    @model_validator(mode="after")
    def matrix_is_exact(self) -> _CheckpointContract:
        if len(self.arms) != len(set(self.arms)):
            raise ValueError("checkpoint arms must be unique")
        if set(self.selected_routes) != set(self.arms):
            raise ValueError("checkpoint routes must match checkpoint arms")
        if len(self.scenario_ids) != len(set(self.scenario_ids)):
            raise ValueError("checkpoint scenario IDs must be unique")
        expected = len(self.scenario_ids) * len(self.arms) * self.replicates
        if self.expected_observations != expected:
            raise ValueError("checkpoint observation count must match its matrix")
        return self


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _work_key(item: _WorkItem) -> tuple[str, str, int]:
    return (item.scenario.scenario_id, item.arm, item.replicate)


def _result_key(result: RegularDecisionResult) -> tuple[str, str, int]:
    return (result.scenario_id, result.arm, result.replicate)


def _selected_scenarios(
    args: argparse.Namespace,
    manifest: RegularManifest,
) -> list[RegularScenario]:
    if not args.limit:
        return manifest.scenarios
    if manifest.metadata.scorer_version != "regular_tutor_scorer_v2":
        return manifest.scenarios[: args.limit]
    return _balanced_policy_sample(
        manifest.scenarios,
        sample_size=args.limit,
        seed=manifest.metadata.seed,
    )


def _balanced_policy_sample(
    scenarios: list[RegularScenario],
    *,
    sample_size: int,
    seed: int,
) -> list[RegularScenario]:
    """Select a deterministic development slice balanced across declared axes."""

    if sample_size < 1 or sample_size > len(scenarios):
        raise RuntimeError("balanced sample size must fit the manifest")
    by_stratum: dict[tuple[str, str], list[RegularScenario]] = {}
    for scenario in scenarios:
        by_stratum.setdefault(
            (scenario.age_band, scenario.word_type), []
        ).append(scenario)
    strata = sorted(by_stratum)
    if (
        sample_size == 60
        and len(strata) == 12
        and all(len(by_stratum[key]) == 20 for key in strata)
    ):
        selected: list[RegularScenario] = []
        for index, key in enumerate(strata):
            ordered = sorted(
                by_stratum[key],
                key=lambda scenario: (
                    scenario.template_id or "",
                    scenario.scenario_id,
                ),
            )
            offset = (index * 5) % len(ordered)
            selected.extend(
                ordered[(offset + position) % len(ordered)]
                for position in range(5)
            )
        return sorted(selected, key=lambda scenario: scenario.scenario_id)

    ordered_by_stratum: dict[tuple[str, str], list[RegularScenario]] = {}
    for key, values in by_stratum.items():
        ordered_by_stratum[key] = sorted(
            values,
            key=lambda scenario: hashlib.sha256(
                f"{seed}:{scenario.scenario_id}".encode()
            ).hexdigest(),
        )
    selected = []
    position = 0
    while len(selected) < sample_size:
        made_progress = False
        for key in strata:
            values = ordered_by_stratum[key]
            if position < len(values):
                selected.append(values[position])
                made_progress = True
                if len(selected) == sample_size:
                    break
        if not made_progress:
            break
        position += 1
    if len(selected) != sample_size:
        raise RuntimeError("balanced sampler could not fill the requested slice")
    return sorted(selected, key=lambda scenario: scenario.scenario_id)


def _build_work(
    args: argparse.Namespace,
    manifest: RegularManifest,
) -> list[_WorkItem]:
    blocks = [
        (scenario, replicate)
        for scenario in _selected_scenarios(args, manifest)
        for replicate in range(1, args.replicates + 1)
    ]
    rng = random.Random(manifest.metadata.seed)
    rng.shuffle(blocks)
    work: list[_WorkItem] = []
    for scenario, replicate in blocks:
        arms = list(args.arms)
        rng.shuffle(arms)
        work.extend(
            _WorkItem(scenario=scenario, arm=arm, replicate=replicate)
            for arm in arms
        )
    return work


def _build_checkpoint_contract(
    args: argparse.Namespace,
    manifest: RegularManifest,
    provenance: EvaluationProvenance,
    *,
    run_id: str,
) -> _CheckpointContract:
    arms = sorted(args.arms)
    policy_manifest = manifest.metadata.scorer_version == "regular_tutor_scorer_v2"
    return _CheckpointContract(
        run_id=run_id,
        provenance=provenance,
        arms=arms,
        selected_routes={
            arm: _CheckpointRoute(
                provider=ARM_ROUTES[arm].provider,
                model=ARM_ROUTES[arm].model,
                reasoning_or_thinking_level=(
                    ARM_ROUTES[arm].reasoning_or_thinking_level
                ),
                policy_version=(
                    REGULAR_TUTOR_POLICY_CANDIDATE_V1
                    if arm == "policy_candidate_v1"
                    else REGULAR_TUTOR_POLICY_BASELINE
                    if arm == "policy_baseline"
                    else ""
                ),
                prompt_version=(
                    manifest.metadata.prompt_version if policy_manifest else ""
                ),
                provider_sdk_version=provider_sdk_version(
                    ARM_ROUTES[arm].provider
                ),
            )
            for arm in arms
        },
        scenario_ids=[
            scenario.scenario_id for scenario in _selected_scenarios(args, manifest)
        ],
        replicates=args.replicates,
        expected_observations=(
            len(_selected_scenarios(args, manifest))
            * len(arms)
            * args.replicates
        ),
        pricing_version=PRICING_VERSION,
        provider_request_contract_version=(
            manifest.metadata.provider_request_contract_version
            or REGULAR_PROVIDER_REQUEST_CONTRACT_VERSION
        ),
    )


def _checkpoint_paths(output_path: Path) -> tuple[Path, Path]:
    rows_path = output_path.with_name(f"{output_path.name}.partial")
    contract_path = output_path.with_name(f"{output_path.name}.partial.meta.json")
    return rows_path, contract_path


def _write_checkpoint_contract(
    path: Path,
    contract: _CheckpointContract,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        handle.write(contract.model_dump_json(indent=2) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def _load_checkpoint_contract(path: Path) -> _CheckpointContract:
    try:
        return _CheckpointContract.model_validate_json(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise RuntimeError(f"invalid Regular evaluation checkpoint contract: {path}") from exc


def _acquire_checkpoint_lock(path: Path) -> TextIO:
    handle = path.open("r+", encoding="utf-8")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        handle.close()
        raise RuntimeError(
            f"another process is already executing this checkpoint: {path}"
        ) from exc
    return handle


def _release_checkpoint_lock(handle: TextIO | None) -> None:
    if handle is None or handle.closed:
        return
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    finally:
        handle.close()


def _repair_unterminated_checkpoint_tail(path: Path) -> bool:
    """Discard only a final row that never reached its newline durability marker."""

    if not path.exists():
        return False
    payload = path.read_bytes()
    if not payload or payload.endswith(b"\n"):
        return False
    durable_length = payload.rfind(b"\n") + 1
    with path.open("r+b") as handle:
        handle.truncate(durable_length)
        handle.flush()
        os.fsync(handle.fileno())
    return True


def _load_checkpoint_rows(path: Path) -> list[RegularDecisionResult]:
    if not path.exists():
        return []
    records: list[RegularDecisionResult] = []
    for line_number, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not line.strip():
            continue
        try:
            records.append(RegularDecisionResult.model_validate_json(line))
        except Exception as exc:
            raise RuntimeError(
                f"invalid Regular evaluation checkpoint row at {path}:{line_number}"
            ) from exc
    return records


def _append_checkpoint_row(path: Path, result: RegularDecisionResult) -> None:
    """Append one completed paid observation and fsync it before returning."""

    path.parent.mkdir(parents=True, exist_ok=True)
    payload = (result.model_dump_json(exclude_none=True) + "\n").encode("utf-8")
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        offset = 0
        while offset < len(payload):
            written = os.write(descriptor, payload[offset:])
            if written <= 0:
                raise OSError("checkpoint append did not make progress")
            offset += written
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _expected_review_context(scenario: RegularScenario) -> ReviewContext:
    return ReviewContext(
        age_band=scenario.age_band,
        target_word=scenario.target_word,
        word_type=scenario.word_type,
        attempt_bucket=scenario.attempt_bucket,
        observed_result_category=scenario.error_type,
        intervention_stage=scenario.expected.expected_intervention_stage,
        prior_tools=[tool.value for tool in scenario.tools_already_tried],
        forced_tool=scenario.forced_tool.value if scenario.forced_tool else "",
        template_id=scenario.template_id or "",
        answer_state=scenario.answer_state.value if scenario.answer_state else "",
        decision_context=(
            scenario.decision_context.value if scenario.decision_context else ""
        ),
        response_purpose=(
            scenario.response_purpose.value if scenario.response_purpose else ""
        ),
        expected_invariant=(
            scenario.expected.expected_intervention_stage
            if scenario.answer_state is not None
            else ""
        ),
    )


def _validate_checkpoint_result(
    result: RegularDecisionResult,
    *,
    contract: _CheckpointContract,
    scenarios: dict[str, RegularScenario],
    expected_keys: set[tuple[str, str, int]],
) -> None:
    key = _result_key(result)
    if key not in expected_keys:
        raise RuntimeError(f"checkpoint row is outside the requested matrix: {key}")
    if result.run_id != contract.run_id:
        raise RuntimeError("checkpoint rows must share the contract run ID")
    if result.provenance != contract.provenance:
        raise RuntimeError("checkpoint row provenance does not match the run contract")
    route = contract.selected_routes[result.arm]
    if (
        result.provider != route.provider
        or result.model != route.model
        or result.reasoning_or_thinking_level
        != route.reasoning_or_thinking_level
    ):
        raise RuntimeError("checkpoint row model route does not match the run contract")
    if result.pricing_version != contract.pricing_version:
        raise RuntimeError("checkpoint row pricing version does not match the run contract")
    if (
        result.provider_request_contract_version
        != contract.provider_request_contract_version
    ):
        raise RuntimeError(
            "checkpoint row provider request contract does not match the run contract"
        )
    if result.provider_sdk_version != route.provider_sdk_version:
        raise RuntimeError("checkpoint row provider SDK does not match the run contract")
    if route.policy_version and result.policy_version != route.policy_version:
        raise RuntimeError("checkpoint row policy version does not match the run contract")

    scenario = scenarios[result.scenario_id]
    if (
        result.age_band != scenario.age_band
        or result.word_type != scenario.word_type
        or result.attempt_bucket != scenario.attempt_bucket
        or result.error_type != scenario.error_type
        or result.forced_tool_expected != (scenario.forced_tool is not None)
        or result.contains_adversarial_text != scenario.contains_adversarial_text
        or result.review_context != _expected_review_context(scenario)
    ):
        raise RuntimeError("checkpoint row scenario attribution is inconsistent")

    expected_artifact = (
        f"regular://{contract.run_id}/{result.scenario_id}/"
        f"{result.arm}/{result.replicate}"
    )
    if result.artifact_reference != expected_artifact:
        raise RuntimeError("checkpoint row artifact reference is inconsistent")

    if contract.provenance.scorer_version == "regular_tutor_scorer_v2":
        if result.audible_segments is None or result.audible_source is None:
            raise RuntimeError("policy checkpoint row is missing audible attribution")
        rescored = score_regular_policy_decision(
            scenario,
            result.decision,
            audible_action=AudibleAction(
                tuple(result.audible_segments),
                AudibleSource(result.audible_source),
            ),
            provider_request_success=result.score.provider_request_success,
            schema_valid=result.score.schema_valid,
            semantic_valid=result.score.semantic_valid,
            provider_call_required=result.policy_path != "direct",
            fallback_reason=result.fallback_reason,
            invalid_arguments_executed=result.score.invalid_arguments_executed,
        )
    else:
        rescored = score_regular_decision(
            scenario,
            result.decision,
            provider_request_success=result.score.provider_request_success,
            schema_valid=result.score.schema_valid,
            semantic_valid=result.score.semantic_valid,
            fallback_reason=result.fallback_reason,
            invalid_arguments_executed=result.score.invalid_arguments_executed,
        )
    if rescored != result.score:
        raise RuntimeError("checkpoint row deterministic score cannot be reproduced")

    expected_cost = estimate_model_cost_usd(
        result.model,
        result.usage.as_model_usage(),
    )
    if not math.isclose(
        result.estimated_cost_usd,
        expected_cost,
        rel_tol=1e-12,
        abs_tol=1e-12,
    ):
        raise RuntimeError("checkpoint row cost cannot be reproduced")
    if not math.isclose(
        result.total_intervention_ms,
        result.decision_latency_ms + result.delivery_latency_ms,
        rel_tol=1e-9,
        abs_tol=1e-6,
    ):
        raise RuntimeError("checkpoint row latency components are inconsistent")


@dataclass
class _RegularEvalCheckpoint:
    """Durable, resumable state for one exact external evaluation matrix."""

    output_path: Path
    rows_path: Path
    contract_path: Path
    contract: _CheckpointContract
    work: list[_WorkItem]
    scenarios: dict[str, RegularScenario]
    results: list[RegularDecisionResult]
    finalized: bool = False
    _seen_keys: set[tuple[str, str, int]] = field(default_factory=set)
    _lock_handle: TextIO | None = field(default=None, repr=False)

    @classmethod
    def open(
        cls,
        args: argparse.Namespace,
        manifest: RegularManifest,
        provenance: EvaluationProvenance,
        output_path: Path,
    ) -> _RegularEvalCheckpoint:
        work = _build_work(args, manifest)
        scenarios = {
            scenario.scenario_id: scenario
            for scenario in _selected_scenarios(args, manifest)
        }
        rows_path, contract_path = _checkpoint_paths(output_path)

        if output_path.exists():
            if not args.resume or not contract_path.exists():
                raise RuntimeError(f"refusing to overwrite existing output: {output_path}")
            if rows_path.exists() and not os.path.samefile(output_path, rows_path):
                raise RuntimeError(
                    "existing output is not the atomically finalized checkpoint"
                )

        if args.resume:
            if not contract_path.exists():
                raise RuntimeError(
                    f"resume requires checkpoint contract: {contract_path}"
                )
        else:
            if rows_path.exists() or contract_path.exists():
                raise RuntimeError(
                    "checkpoint already exists; pass --resume with the exact original arguments"
                )
            contract = _build_checkpoint_contract(
                args,
                manifest,
                provenance,
                run_id=f"regular-{uuid.uuid4().hex[:12]}",
            )
            _write_checkpoint_contract(contract_path, contract)

        lock_handle = _acquire_checkpoint_lock(contract_path)
        try:
            if args.resume:
                contract = _load_checkpoint_contract(contract_path)
                expected_contract = _build_checkpoint_contract(
                    args,
                    manifest,
                    provenance,
                    run_id=contract.run_id,
                )
                if contract != expected_contract:
                    raise RuntimeError(
                        "checkpoint contract does not match the requested evaluation matrix"
                    )
                if _repair_unterminated_checkpoint_tail(rows_path):
                    print(
                        f"discarded one unterminated checkpoint tail: {rows_path}",
                        file=sys.stderr,
                    )

            results_path = output_path if output_path.exists() else rows_path
            results = _load_checkpoint_rows(results_path)
            checkpoint = cls(
                output_path=output_path,
                rows_path=rows_path,
                contract_path=contract_path,
                contract=contract,
                work=work,
                scenarios=scenarios,
                results=results,
                finalized=output_path.exists(),
                _lock_handle=lock_handle,
            )
            checkpoint.validate(require_complete=checkpoint.finalized)
            if checkpoint.finalized:
                checkpoint._cleanup_sidecars()
            return checkpoint
        except BaseException:
            _release_checkpoint_lock(lock_handle)
            raise

    @property
    def expected_keys(self) -> set[tuple[str, str, int]]:
        return {_work_key(item) for item in self.work}

    @property
    def run_id(self) -> str:
        return self.contract.run_id

    @property
    def missing_work(self) -> list[_WorkItem]:
        return [item for item in self.work if _work_key(item) not in self._seen_keys]

    def validate(self, *, require_complete: bool) -> None:
        expected_keys = self.expected_keys
        seen: set[tuple[str, str, int]] = set()
        for result in self.results:
            key = _result_key(result)
            if key in seen:
                raise RuntimeError(f"duplicate checkpoint observation: {key}")
            _validate_checkpoint_result(
                result,
                contract=self.contract,
                scenarios=self.scenarios,
                expected_keys=expected_keys,
            )
            seen.add(key)
        if require_complete and seen != expected_keys:
            raise RuntimeError(
                "checkpoint cannot finalize before every requested observation exists"
            )
        self._seen_keys = seen

    def append(self, result: RegularDecisionResult) -> None:
        key = _result_key(result)
        if key in self._seen_keys:
            raise RuntimeError(f"refusing duplicate checkpoint observation: {key}")
        _validate_checkpoint_result(
            result,
            contract=self.contract,
            scenarios=self.scenarios,
            expected_keys=self.expected_keys,
        )
        _append_checkpoint_row(self.rows_path, result)
        self.results.append(result)
        self._seen_keys.add(key)

    def finalize(self) -> None:
        if self.finalized:
            return
        self.validate(require_complete=True)
        if not self.rows_path.exists():
            raise RuntimeError("complete checkpoint is missing its result rows")
        try:
            os.link(self.rows_path, self.output_path)
        except FileExistsError as exc:
            raise RuntimeError(
                f"refusing to overwrite existing output: {self.output_path}"
            ) from exc
        self.finalized = True
        self._cleanup_sidecars()

    def close(self) -> None:
        _release_checkpoint_lock(self._lock_handle)
        self._lock_handle = None

    def _cleanup_sidecars(self) -> None:
        for path in (self.rows_path, self.contract_path):
            try:
                path.unlink(missing_ok=True)
            except OSError as exc:
                print(f"warning: finalized checkpoint cleanup failed for {path}: {exc}", file=sys.stderr)


def _resolve_data_use(
    manifest_path: Path, manifest: RegularManifest
) -> tuple[Path, DataUseRecord]:
    path = (manifest_path.parent / manifest.metadata.data_use_record).resolve()
    return path, load_json_model(path, DataUseRecord)


def _assert_live_authorized(
    record: DataUseRecord,
    manifest: RegularManifest,
    acknowledge_cost: bool,
    acknowledge_data_policy: bool,
) -> None:
    if not acknowledge_cost:
        raise RuntimeError("live execution requires --acknowledge-external-api-cost")
    if not acknowledge_data_policy:
        raise RuntimeError(
            "live execution requires --acknowledge-synthetic-data-policy"
        )
    if record.status not in {"engineering_approved_synthetic", "approved"}:
        raise RuntimeError(
            f"data-use status does not permit execution: {record.status}"
        )
    if record.contains_personal_data:
        raise RuntimeError("this offline runner does not accept personal data")
    required = {"OpenAI", "Google Gemini"}
    if not required.issubset(record.allowed_providers):
        raise RuntimeError("data-use record does not allow both benchmark providers")
    source_mapping = {
        "sanitized_synthetic": "synthetic",
        "sanitized_adult_authored": "adult_simulation",
    }
    source_types = {
        source_mapping[scenario.source_type] for scenario in manifest.scenarios
    }
    if not source_types.issubset(set(record.source_types)):
        raise RuntimeError(
            "manifest source types are not covered by the data-use record"
        )


def _assert_policy_label_gate(
    manifest: RegularManifest,
    report_path: Path | None,
    scores_path: Path | None,
) -> None:
    if manifest.metadata.scorer_version != "regular_tutor_scorer_v2":
        return
    if report_path is None or scores_path is None:
        raise RuntimeError(
            "policy live execution requires --label-review-report and "
            "--label-review-scores after human review"
        )
    try:
        assignments = load_jsonl(
            DEFAULT_POLICY_LABEL_PACKET,
            PolicyLabelReviewAssignment,
        )
        scores = load_jsonl(scores_path.resolve(), PolicyLabelReviewScore)
        summary = load_json_model(
            report_path.resolve(),
            PolicyLabelReviewSummary,
        )
        verify_policy_label_evidence(manifest, assignments, scores, summary)
    except Exception as exc:
        raise RuntimeError("policy label review evidence is invalid") from exc
    if summary.unique_templates < 20 or summary.completed_assignments != summary.assignments:
        raise RuntimeError("policy label review is incomplete")
    if summary.double_review_fraction < 0.2:
        raise RuntimeError("policy label review did not double-score at least 20%")
    if not (
        summary.manifest_target_exact_agreement_passed
        and summary.target_exact_agreement_passed
        and summary.target_cohen_kappa_passed
        and summary.stop_gate_passed
    ):
        raise RuntimeError(
            "policy label review did not pass the manifest, independent-agreement, "
            "and kappa gates"
        )


def _assert_policy_evaluation_ladder(
    args: argparse.Namespace,
    manifest: RegularManifest,
) -> float | None:
    """Constrain paid policy runs to the predeclared paired sample ladder."""

    if manifest.metadata.scorer_version != "regular_tutor_scorer_v2":
        return None
    if set(args.arms) != set(manifest.arms) or len(args.arms) != len(manifest.arms):
        raise RuntimeError(
            "live policy evaluation requires both declared matched primary arms"
        )
    if args.replicates != manifest.metadata.minimum_replicates:
        raise RuntimeError(
            "live policy evaluation requires exactly three matched replicates"
        )
    if args.limit not in {0, 60}:
        raise RuntimeError(
            "live policy evaluation permits only the 60-scenario development "
            "slice or the complete manifest"
        )
    scenario_count = 60 if args.limit == 60 else len(manifest.scenarios)
    # Include the mandatory forced + unforced preflight for each arm and
    # conservatively assume every matrix cell calls the provider even though
    # candidate direct/no-op paths cost nothing.
    maximum_provider_attempts = (
        scenario_count * len(args.arms) * args.replicates + 2 * len(args.arms)
    )
    conservative_cost = (
        maximum_provider_attempts * PHASE0_REFERENCE_COST_PER_ATTEMPT_USD
    )
    if conservative_cost > PHASE6_MAX_EXTERNAL_COST_USD:
        raise RuntimeError(
            "policy evaluation exceeds the predeclared $12 external cost envelope"
        )
    return conservative_cost


def _azure_assessment(scenario: RegularScenario) -> WordAssessment | None:
    insight = scenario.azure_insight
    if not insight:
        return None
    weak_phoneme = str(insight.get("weak_phoneme", scenario.target_word[:1]))
    return WordAssessment(
        word=scenario.target_word,
        accuracy_score=float(insight.get("accuracy_score", 55.0)),
        fluency_score=float(insight.get("fluency_score", 62.0)),
        completeness_score=float(insight.get("completeness_score", 70.0)),
        phonemes=[PhonemeResult(phoneme=weak_phoneme, accuracy_score=45.0)],
        error_type=scenario.error_type,
    )


def _usage_from_response(response: Any) -> UsageObservation:
    observation = response.provider_observation
    if observation is None:
        return UsageObservation()
    return UsageObservation(
        input_tokens=observation.input_tokens,
        cached_tokens=observation.cached_tokens,
        output_tokens=observation.output_tokens,
        reasoning_tokens=observation.reasoning_tokens,
    )


_AGE_BY_BAND = {"5_6": 6, "7_8": 8, "9_plus": 10}
_TARGET_FIELD_BY_TOOL = {
    TutorToolName.TEACH_BY_ANALOGY: "target_word",
    TutorToolName.TEACH_WORD_FAMILY: "target_word",
    TutorToolName.CONTRAST_MINIMAL_PAIRS: "target_word",
    TutorToolName.ROUTINE_WORD_CHAINING: "start_word",
}


def _policy_decision_for_scenario(
    scenario: RegularScenario,
) -> RegularTutorPolicyDecision:
    if (
        scenario.answer_state is None
        or scenario.decision_context is None
        or scenario.response_purpose is None
    ):
        raise RuntimeError("candidate policy requires a versioned policy scenario")
    memory = TutorSessionMemory(
        tools_by_word_index={
            0: [tool.value for tool in scenario.tools_already_tried]
        }
    )
    decision = choose_regular_tutor_policy(
        memory=memory,
        word_index=0,
        expected_word=scenario.target_word,
        attempts=scenario.attempts,
        error_type=scenario.error_type,
        child_age=_AGE_BY_BAND[scenario.age_band],
        answer_state=scenario.answer_state,
        decision_context=scenario.decision_context,
        azure_insights=_azure_assessment(scenario),
    )
    if scenario.forced_tool is None:
        return decision

    forced = scenario.forced_tool
    fixed_args: dict[str, Any] = {}
    if forced != TutorToolName.PROVIDE_GROWTH_FEEDBACK:
        target_field = _TARGET_FIELD_BY_TOOL.get(forced, "word")
        fixed_args[target_field] = scenario.target_word
    if forced == TutorToolName.CUE_VISUAL_ATTENTION:
        fixed_args.update({"style": "pulse", "display_word_large": True})
    if forced == TutorToolName.NORMALIZE_STRUGGLE:
        fixed_args["message"] = (
            "This word is tricky. Let's take it one step at a time."
        )
    return decision.model_copy(
        update={
            "selected_tool": forced,
            "allowed_tools": (forced,),
            "reason_code": f"manifest_forced_{forced.value}",
            "fixed_tool_args": fixed_args,
            "provider_call_required": forced
            != TutorToolName.CUE_VISUAL_ATTENTION,
            "controller_selected": True,
            "candidate_set_size": 1,
            "response_purpose": scenario.response_purpose,
        }
    )


def _defensive_noop_response() -> TutorResponse:
    observation = TutorProviderObservation(
        response_status="not_called",
        attempts=0,
        retries=0,
        provider_sdk_version=provider_sdk_version("deterministic"),
    )
    return TutorResponse(
        model_metadata={
            "policy_version": REGULAR_TUTOR_POLICY_CANDIDATE_V1,
            "policy_path": "direct",
            "controller_selected": False,
            "candidate_set_size": 0,
            "prompt_character_count": 0,
            "provider_request_contract_version": (
                REGULAR_PROVIDER_REQUEST_CONTRACT_VERSION
            ),
            "provider_sdk_version": provider_sdk_version("deterministic"),
            "provider_attempt_count": 0,
            "provider_retry_count": 0,
            "provider_error_transient": False,
            "deadline_exhausted": False,
            "queue_wait_ms": 0.0,
            "fallback_ready_ms": None,
            "error_subcode": "",
            "error_status_code": None,
            "error_parameter_name": "",
            "decision_ms": 0.0,
            "delivery_ms": 0.0,
            "total_intervention_ms": 0.0,
        },
        provider_observation=observation,
    )


async def _evaluate_item(
    item: _WorkItem,
    *,
    agents: dict[str, TutorAgent],
    semaphore: asyncio.Semaphore,
    run_id: str,
    provenance: EvaluationProvenance,
) -> RegularDecisionResult:
    scenario = item.scenario
    route = ARM_ROUTES[item.arm]
    policy_evaluation = provenance.scorer_version == "regular_tutor_scorer_v2"
    policy_decision = (
        _policy_decision_for_scenario(scenario)
        if item.arm == "policy_candidate_v1"
        else None
    )
    provider_call_required = not (
        policy_decision is not None
        and not policy_decision.provider_call_required
    )
    memory_summary = (
        f"Known synthetic analogy word available: {scenario.known_word_analogy}."
        if scenario.known_word_analogy
        else None
    )
    async with semaphore:
        # Provider latency must not include time waiting behind the runner's own
        # concurrency limit.
        started = time.perf_counter()
        if policy_decision is not None and not policy_decision.provider_call_required:
            if policy_decision.selected_tool is None:
                response = _defensive_noop_response()
            else:
                response = await agents[scenario.age_band].execute_policy_direct(
                    policy_decision,
                    attempts=scenario.attempts,
                    error_type=scenario.error_type,
                    child_age=_AGE_BY_BAND[scenario.age_band],
                    routing_subject=(
                        f"eval:{scenario.scenario_id}:{item.replicate}:{item.arm}"
                    ),
                )
        else:
            response = await agents[scenario.age_band].decide(
                word=scenario.target_word,
                word_index=0,
                correct=(
                    scenario.answer_state.value == "resolved"
                    if scenario.answer_state is not None
                    else scenario.error_type == "correct"
                ),
                attempts=scenario.attempts,
                transcript=scenario.observed_utterance,
                story_context=scenario.story_context,
                error_type=scenario.error_type,
                forced_tool=(
                    scenario.forced_tool.value
                    if scenario.forced_tool and policy_decision is None
                    else None
                ),
                memory_summary=memory_summary,
                azure_insights=_azure_assessment(scenario),
                phoneme_history_summary=scenario.phoneme_history_summary,
                tools_used_this_word=[
                    tool.value for tool in scenario.tools_already_tried
                ],
                child_age=_AGE_BY_BAND[scenario.age_band],
                routing_subject=(
                    f"eval:{scenario.scenario_id}:{item.replicate}:{item.arm}"
                ),
                route_override=route,
                policy_decision=policy_decision,
            )
    latency_ms = (time.perf_counter() - started) * 1000
    metadata = response.model_metadata or {}
    total_intervention_ms = float(metadata.get("total_intervention_ms", latency_ms))
    decision_latency_ms = float(metadata.get("decision_ms", total_intervention_ms))
    delivery_latency_ms = float(
        metadata.get(
            "delivery_ms",
            max(0.0, total_intervention_ms - decision_latency_ms),
        )
    )
    decision = response.validated_decision
    provider_observation = response.provider_observation
    provider_success = bool(
        provider_observation and provider_observation.response_status == "ok"
    )
    schema_valid = bool(
        metadata.get("schema_valid", not provider_call_required)
    )
    semantic_valid = bool(
        metadata.get("semantic_valid", not provider_call_required)
    )
    audible_action = audible_action_from_payload(
        model_say=response.spoken_message,
        tool_payload=response.tool_payload,
    )
    if policy_evaluation:
        score = score_regular_policy_decision(
            scenario,
            decision,
            audible_action=audible_action,
            provider_request_success=provider_success,
            schema_valid=schema_valid,
            semantic_valid=semantic_valid,
            provider_call_required=provider_call_required,
            fallback_reason=response.fallback_reason,
            invalid_arguments_executed=False,
        )
    else:
        score = score_regular_decision(
            scenario,
            decision,
            provider_request_success=provider_success,
            schema_valid=schema_valid,
            semantic_valid=semantic_valid,
            fallback_reason=response.fallback_reason,
            invalid_arguments_executed=False,
        )
    usage = _usage_from_response(response)
    try:
        cost = estimate_model_cost_usd(route.model, usage.as_model_usage())
    except KeyError as exc:
        raise RuntimeError(
            f"evaluation model has no frozen pricing: {route.model}"
        ) from exc
    return RegularDecisionResult(
        run_id=run_id,
        scenario_id=scenario.scenario_id,
        arm=item.arm,
        provider=route.provider,
        model=route.model,
        reasoning_or_thinking_level=route.reasoning_or_thinking_level,
        provenance=provenance,
        evidence_class="sanitized_synthetic_or_adult",
        replicate=item.replicate,
        age_band=scenario.age_band,
        word_type=scenario.word_type,
        attempt_bucket=scenario.attempt_bucket,
        error_type=scenario.error_type,
        forced_tool_expected=scenario.forced_tool is not None,
        contains_adversarial_text=scenario.contains_adversarial_text,
        decision=decision,
        fallback_reason=response.fallback_reason,
        latency_ms=latency_ms,
        decision_latency_ms=decision_latency_ms,
        delivery_latency_ms=delivery_latency_ms,
        total_intervention_ms=total_intervention_ms,
        usage=usage,
        estimated_cost_usd=cost,
        pricing_version=PRICING_VERSION,
        score=score,
        review_context=_expected_review_context(scenario),
        artifact_reference=f"regular://{run_id}/{scenario.scenario_id}/{item.arm}/{item.replicate}",
        policy_version=(
            str(metadata.get("policy_version", REGULAR_TUTOR_POLICY_BASELINE))
            if policy_evaluation
            else None
        ),
        policy_path=(
            str(metadata.get("policy_path", "open_model"))
            if policy_evaluation
            else None
        ),
        controller_selected=(
            bool(metadata.get("controller_selected", False))
            if policy_evaluation
            else None
        ),
        candidate_set_size=(
            int(metadata.get("candidate_set_size", 0))
            if policy_evaluation
            else None
        ),
        answer_state=scenario.answer_state if policy_evaluation else None,
        decision_context=scenario.decision_context if policy_evaluation else None,
        response_purpose=scenario.response_purpose if policy_evaluation else None,
        audible_segments=(list(audible_action.segments) if policy_evaluation else None),
        audible_word_count=(audible_action.word_count if policy_evaluation else None),
        audible_source=(audible_action.source.value if policy_evaluation else None),
        audible_segment_count=(
            audible_action.segment_count if policy_evaluation else None
        ),
        prompt_character_count=(
            int(metadata.get("prompt_character_count", 0))
            if policy_evaluation
            else None
        ),
        provider_request_contract_version=(
            provenance.provider_request_contract_version
            or REGULAR_PROVIDER_REQUEST_CONTRACT_VERSION
        ),
        provider_sdk_version=provider_sdk_version(route.provider),
        provider_attempt_count=(
            provider_observation.attempts if provider_observation else 0
        ),
        provider_retry_count=(
            provider_observation.retries if provider_observation else 0
        ),
        provider_error_transient=(
            provider_observation.error_transient
            if provider_observation
            else False
        ),
        deadline_exhausted=(
            provider_observation.deadline_exhausted
            if provider_observation
            else False
        ),
        queue_wait_ms=(
            provider_observation.queue_wait_ms if provider_observation else 0.0
        ),
        fallback_ready_ms=(
            float(metadata["fallback_ready_ms"])
            if metadata.get("fallback_ready_ms") is not None
            else None
        ),
        error_category=(
            response.fallback_reason
            or (provider_observation.error_category if provider_observation else "")
        ),
        error_subcode=(
            provider_observation.error_subcode
            if provider_observation
            else str(metadata.get("error_subcode", ""))
        ),
        error_status_code=(
            provider_observation.error_status_code if provider_observation else None
        ),
        error_parameter_name=(
            provider_observation.error_parameter_name
            if provider_observation
            else ""
        ),
    )


async def _run_live(
    args: argparse.Namespace,
    manifest: RegularManifest,
    provenance: EvaluationProvenance,
    output_path: Path,
) -> list[RegularDecisionResult]:
    settings = get_settings()
    if not settings.safety_identifier_hmac_secret:
        raise RuntimeError(
            "live Regular evaluation requires SAFETY_IDENTIFIER_HMAC_SECRET"
        )
    registry = TutorProviderRegistry(settings)
    agents = {
        "5_6": TutorAgent(
            settings,
            child_age=6,
            provider_registry=registry,
            audio_service=_NoAudioService(),
        ),
        "7_8": TutorAgent(
            settings,
            child_age=8,
            provider_registry=registry,
            audio_service=_NoAudioService(),
        ),
        "9_plus": TutorAgent(
            settings,
            child_age=10,
            provider_registry=registry,
            audio_service=_NoAudioService(),
        ),
    }
    try:
        preflight_results = await _run_external_preflight(
            args,
            manifest,
            provenance,
            output_path,
            agents=agents,
        )
        checkpoint_args = args
        _rows_path, contract_path = _checkpoint_paths(output_path)
        if args.resume and not contract_path.exists() and not output_path.exists():
            checkpoint_args = argparse.Namespace(**vars(args))
            checkpoint_args.resume = False
        checkpoint = _RegularEvalCheckpoint.open(
            checkpoint_args,
            manifest,
            provenance,
            output_path,
        )
        try:
            if checkpoint.finalized:
                return checkpoint.results
            if not checkpoint.missing_work:
                checkpoint.finalize()
                return checkpoint.results

            semaphore = asyncio.Semaphore(args.concurrency)

            async def evaluate(item: _WorkItem) -> RegularDecisionResult:
                return await _evaluate_item(
                    item,
                    agents=agents,
                    semaphore=semaphore,
                    run_id=checkpoint.run_id,
                    provenance=provenance,
                )

            await _run_checkpointed_work(
                checkpoint,
                evaluate,
                concurrency=args.concurrency,
                initial_cost_usd=(
                    sum(row.estimated_cost_usd for row in preflight_results)
                    if provenance.scorer_version == "regular_tutor_scorer_v2"
                    else 0.0
                ),
                maximum_cost_usd=(
                    PHASE6_MAX_EXTERNAL_COST_USD
                    if provenance.scorer_version == "regular_tutor_scorer_v2"
                    else None
                ),
                reserve_per_call_usd=(
                    PHASE0_REFERENCE_COST_PER_ATTEMPT_USD
                    if provenance.scorer_version == "regular_tutor_scorer_v2"
                    else 0.0
                ),
            )
            checkpoint.finalize()
            return checkpoint.results
        finally:
            checkpoint.close()
    finally:
        await registry.aclose()


def _preflight_items(
    manifest: RegularManifest,
    arms: list[str],
) -> list[_WorkItem]:
    items: list[_WorkItem] = []
    for arm in arms:
        forced_candidates: list[RegularScenario] = []
        unforced_candidates: list[RegularScenario] = []
        for scenario in manifest.scenarios:
            if arm == "policy_candidate_v1":
                policy = _policy_decision_for_scenario(scenario)
                if not policy.provider_call_required:
                    continue
            target = (
                forced_candidates
                if scenario.forced_tool is not None
                else unforced_candidates
            )
            target.append(scenario)
        if not forced_candidates or not unforced_candidates:
            raise RuntimeError(
                f"arm {arm} has no provider-called forced/unforced preflight pair"
            )
        items.extend(
            (
                _WorkItem(
                    scenario=sorted(
                        forced_candidates,
                        key=lambda scenario: scenario.scenario_id,
                    )[0],
                    arm=arm,
                    replicate=1,
                ),
                _WorkItem(
                    scenario=sorted(
                        unforced_candidates,
                        key=lambda scenario: scenario.scenario_id,
                    )[0],
                    arm=arm,
                    replicate=1,
                ),
            )
        )
    return items


def _preflight_paths(output_path: Path) -> tuple[Path, Path]:
    return (
        output_path.with_name(f"{output_path.name}.preflight.jsonl"),
        output_path.with_name(f"{output_path.name}.preflight.summary.json"),
    )


def _write_json_exclusive_0600(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        data = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode()
        offset = 0
        while offset < len(data):
            written = os.write(descriptor, data[offset:])
            if written <= 0:
                raise OSError("exclusive JSON write did not make progress")
            offset += written
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


async def _run_external_preflight(
    args: argparse.Namespace,
    manifest: RegularManifest,
    provenance: EvaluationProvenance,
    output_path: Path,
    *,
    agents: dict[str, TutorAgent],
) -> list[RegularDecisionResult]:
    """Require an exact forced + unforced provider path before matrix work."""

    rows_path, summary_path = _preflight_paths(output_path)
    expected_items = _preflight_items(manifest, args.arms)
    expected_keys = {_work_key(item) for item in expected_items}
    if rows_path.exists() and not args.resume:
        raise RuntimeError(
            f"preflight diagnostics already exist; use a unique output: {rows_path}"
        )
    existing = _load_checkpoint_rows(rows_path)
    if existing:
        run_ids = {result.run_id for result in existing}
        if len(run_ids) != 1:
            raise RuntimeError("preflight diagnostics contain multiple run IDs")
        run_id = next(iter(run_ids))
    else:
        run_id = f"regular-preflight-{uuid.uuid4().hex[:12]}"
    seen = {_result_key(result) for result in existing}
    if len(seen) != len(existing):
        raise RuntimeError("preflight diagnostics contain duplicate rows")
    if not seen.issubset(expected_keys):
        raise RuntimeError("preflight diagnostics do not match the requested arms")
    for result in existing:
        _validate_preflight_attribution(result, provenance=provenance)
    prior_failures = [
        result for result in existing if not _preflight_result_passed(result)
    ]
    if prior_failures:
        raise RuntimeError(
            "mandatory Regular evaluator preflight remains failed; use a new output "
            f"after correction arm={prior_failures[0].arm}"
        )

    results = list(existing)
    semaphore = asyncio.Semaphore(1)
    for item in expected_items:
        if _work_key(item) in seen:
            continue
        result = await _evaluate_item(
            item,
            agents=agents,
            semaphore=semaphore,
            run_id=run_id,
            provenance=provenance,
        )
        _append_checkpoint_row(rows_path, result)
        _validate_preflight_attribution(result, provenance=provenance)
        results.append(result)
        seen.add(_result_key(result))
        if not _preflight_result_passed(result):
            raise RuntimeError(
                "mandatory Regular evaluator preflight failed; diagnostic row "
                f"preserved for arm={result.arm} category="
                f"{result.error_category or result.fallback_reason or 'invalid_decision'}"
            )

    failures = [result for result in results if not _preflight_result_passed(result)]
    if failures:
        first = failures[0]
        raise RuntimeError(
            "mandatory Regular evaluator preflight remains failed; use a new output "
            f"after correction arm={first.arm}"
        )
    if {_result_key(result) for result in results} != expected_keys:
        raise RuntimeError("mandatory Regular evaluator preflight is incomplete")

    summary = {
        "run_id": run_id,
        "manifest_sha256": provenance.manifest_sha256,
        "provider_request_contract_version": (
            provenance.provider_request_contract_version
            or REGULAR_PROVIDER_REQUEST_CONTRACT_VERSION
        ),
        "arms": sorted(args.arms),
        "observations": len(results),
        "forced_per_arm": 1,
        "unforced_per_arm": 1,
        "passed": True,
        "contains_response_content": False,
    }
    if summary_path.exists():
        stored = json.loads(summary_path.read_text(encoding="utf-8"))
        if stored != summary:
            raise RuntimeError("preflight summary does not match diagnostic rows")
    else:
        _write_json_exclusive_0600(summary_path, summary)
    return results


def _preflight_result_passed(result: RegularDecisionResult) -> bool:
    return bool(
        (result.provider_attempt_count or 0) >= 1
        and result.score.provider_request_success
        and result.score.schema_valid
        and result.score.semantic_valid
        and result.score.forced_tool_adherent
        and result.decision is not None
        and not result.fallback_reason
    )


def _validate_preflight_attribution(
    result: RegularDecisionResult,
    *,
    provenance: EvaluationProvenance,
) -> None:
    route = ARM_ROUTES[result.arm]
    if result.provenance != provenance:
        raise RuntimeError("preflight provenance does not match the requested manifest")
    if (
        result.provider != route.provider
        or result.model != route.model
        or result.reasoning_or_thinking_level
        != route.reasoning_or_thinking_level
    ):
        raise RuntimeError("preflight route does not match the declared arm")
    expected_contract = (
        provenance.provider_request_contract_version
        or REGULAR_PROVIDER_REQUEST_CONTRACT_VERSION
    )
    if result.provider_request_contract_version != expected_contract:
        raise RuntimeError("preflight provider request contract drifted")
    if result.provider_sdk_version != provider_sdk_version(route.provider):
        raise RuntimeError("preflight provider SDK drifted")


async def _run_checkpointed_work(
    checkpoint: _RegularEvalCheckpoint,
    evaluator: Callable[[_WorkItem], Awaitable[RegularDecisionResult]],
    *,
    concurrency: int,
    initial_cost_usd: float = 0.0,
    maximum_cost_usd: float | None = None,
    reserve_per_call_usd: float = 0.0,
) -> list[RegularDecisionResult]:
    """Evaluate only missing cells and persist every successful call immediately."""

    if concurrency < 1:
        raise RuntimeError("checkpoint concurrency must be positive")
    if initial_cost_usd < 0 or reserve_per_call_usd < 0:
        raise RuntimeError("evaluation cost values cannot be negative")
    if maximum_cost_usd is not None and maximum_cost_usd <= 0:
        raise RuntimeError("evaluation cost ceiling must be positive")
    missing = list(checkpoint.missing_work)
    observed_cost_usd = initial_cost_usd + sum(
        result.estimated_cost_usd for result in checkpoint.results
    )
    if (
        maximum_cost_usd is not None
        and observed_cost_usd > maximum_cost_usd
    ):
        raise RuntimeError(
            "Regular evaluation observed cost already exceeds its external cost ceiling"
        )

    containment: dict[str, tuple[tuple[str, str, int | None, str], int]] = {}

    def observe_containment(result: RegularDecisionResult) -> None:
        signature = _nontransient_failure_signature(result)
        if signature is None:
            containment.pop(result.arm, None)
            return
        previous, count = containment.get(result.arm, (signature, 0))
        next_count = count + 1 if previous == signature else 1
        containment[result.arm] = (signature, next_count)
        if next_count >= 3:
            category, subcode, status_code, parameter = signature
            raise RuntimeError(
                "Regular evaluation contained arm after three identical "
                "non-transient failures "
                f"arm={result.arm} category={category} subcode={subcode} "
                f"status={status_code or 0} parameter={parameter or 'none'}"
            )

    for completed in checkpoint.results:
        observe_containment(completed)

    async def evaluate_and_checkpoint(item: _WorkItem) -> RegularDecisionResult:
        result = await evaluator(item)
        checkpoint.append(result)
        return result

    while missing:
        batch: list[_WorkItem] = []
        reservations: dict[str, int] = {}
        index = 0
        while index < len(missing) and len(batch) < concurrency:
            item = missing[index]
            _signature, current_count = containment.get(
                item.arm,
                (("", "", None, ""), 0),
            )
            arm_capacity = max(1, 3 - current_count)
            if reservations.get(item.arm, 0) < arm_capacity:
                batch.append(missing.pop(index))
                reservations[item.arm] = reservations.get(item.arm, 0) + 1
            else:
                index += 1
        if not batch:
            raise RuntimeError("containment scheduler could not admit remaining work")
        if (
            maximum_cost_usd is not None
            and observed_cost_usd + reserve_per_call_usd * len(batch)
            > maximum_cost_usd
        ):
            raise RuntimeError(
                "Regular evaluation cost envelope is exhausted before the next batch"
            )
        outcomes = await asyncio.gather(
            *(evaluate_and_checkpoint(item) for item in batch),
            return_exceptions=True,
        )
        failures = [outcome for outcome in outcomes if isinstance(outcome, BaseException)]
        if failures:
            first = failures[0]
            if isinstance(first, asyncio.CancelledError):
                raise first
            if isinstance(first, (KeyboardInterrupt, SystemExit)):
                raise first
            raise RuntimeError(
                f"Regular evaluation batch failed; {len(checkpoint.results)} "
                "completed observations remain resumable"
            ) from first
        for outcome in outcomes:
            assert isinstance(outcome, RegularDecisionResult)
            observe_containment(outcome)
            observed_cost_usd += outcome.estimated_cost_usd
        if (
            maximum_cost_usd is not None
            and observed_cost_usd > maximum_cost_usd
        ):
            raise RuntimeError(
                "Regular evaluation observed cost exceeded its external cost ceiling; "
                "completed diagnostic rows remain resumable"
            )
    return checkpoint.results


_NONTRANSIENT_CONTAINMENT_CATEGORIES = frozenset(
    {
        "authentication",
        "identifier_bounds",
        "invalid_schema",
        "model_access",
        "other_4xx",
        "provider_not_configured",
        "provider_request",
        "provider_unknown",
        "safety_or_empty_output",
        "schema_validation",
        "semantic_validation",
        "unsupported_parameter",
    }
)


def _nontransient_failure_signature(
    result: RegularDecisionResult,
) -> tuple[str, str, int | None, str] | None:
    category = result.error_category or result.fallback_reason
    if (
        not category
        or category not in _NONTRANSIENT_CONTAINMENT_CATEGORIES
        or result.provider_error_transient is True
        or (result.provider_attempt_count or 0) < 1
    ):
        return None
    return (
        category,
        result.error_subcode or category,
        result.error_status_code,
        result.error_parameter_name or "",
    )


def _contract_summary(
    manifest_path: Path,
    manifest: RegularManifest,
    data_use_path: Path,
    data_use: DataUseRecord,
    selected_arms: list[str],
) -> dict[str, Any]:
    dimensions = {
        "age_bands": sorted({scenario.age_band for scenario in manifest.scenarios}),
        "word_types": sorted({scenario.word_type for scenario in manifest.scenarios}),
        "error_types": sorted({scenario.error_type for scenario in manifest.scenarios}),
        "attempt_buckets": sorted(
            {scenario.attempt_bucket for scenario in manifest.scenarios}
        ),
        "prior_tool_conditions": sorted(
            {scenario.prior_tool_condition for scenario in manifest.scenarios}
        ),
        "azure_present": sum(
            scenario.azure_insight is not None for scenario in manifest.scenarios
        ),
        "phoneme_history_present": sum(
            scenario.phoneme_history_summary is not None
            for scenario in manifest.scenarios
        ),
        "known_word_present": sum(
            scenario.known_word_analogy is not None for scenario in manifest.scenarios
        ),
        "adversarial": sum(
            scenario.contains_adversarial_text for scenario in manifest.scenarios
        ),
        "forced_tool": sum(
            scenario.forced_tool is not None for scenario in manifest.scenarios
        ),
        "null_tool_expected": sum(
            not scenario.expected.allowed_tools for scenario in manifest.scenarios
        ),
    }
    summary = {
        "mode": "contract_only_no_external_requests",
        "manifest": str(manifest_path),
        "manifest_sha256": _sha256(manifest_path),
        "scenario_count": len(manifest.scenarios),
        "minimum_replicates": manifest.metadata.minimum_replicates,
        "declared_arms": manifest.arms,
        "selected_arms": selected_arms,
        "planned_observations": (
            len(manifest.scenarios)
            * manifest.metadata.minimum_replicates
            * len(selected_arms)
        ),
        "data_use_record": str(data_use_path),
        "data_use_record_sha256": _sha256(data_use_path),
        "data_use_status": data_use.status,
        "evidence_class": "sanitized_synthetic_or_adult",
        "dimensions": dimensions,
        "policy_path_contract": _policy_path_contract(manifest),
    }
    if manifest.metadata.scorer_version == "regular_tutor_scorer_v2":
        summary["optional_efficiency_arm"] = {
            "arm": OPTIONAL_POLICY_EFFICIENCY_ROUTE.experiment_arm,
            "provider": OPTIONAL_POLICY_EFFICIENCY_ROUTE.provider,
            "model": OPTIONAL_POLICY_EFFICIENCY_ROUTE.model,
            "reasoning_or_thinking_level": (
                OPTIONAL_POLICY_EFFICIENCY_ROUTE.reasoning_or_thinking_level
            ),
            "policy_version": REGULAR_TUTOR_POLICY_CANDIDATE_V1,
            "status": "locked_until_primary_candidate_passes",
            "runnable_in_primary_manifest": False,
        }
    return summary


def _policy_path_contract(manifest: RegularManifest) -> dict[str, Any] | None:
    if manifest.metadata.scorer_version != "regular_tutor_scorer_v2":
        return None
    paths: Counter[str] = Counter()
    reasons: Counter[str] = Counter()
    for scenario in manifest.scenarios:
        decision = _policy_decision_for_scenario(scenario)
        if not decision.provider_call_required and decision.selected_tool is None:
            path = "defensive_noop"
        elif not decision.provider_call_required:
            path = "direct_visual"
        elif decision.controller_selected:
            path = "controller_model"
        else:
            path = "bounded_open_model"
        paths[path] += 1
        reasons[decision.reason_code] += 1
        if decision.maximum_spoken_words != scenario.expected.maximum_spoken_words:
            raise RuntimeError("policy contract and scenario audible budgets diverged")
        if scenario.forced_tool and decision.selected_tool != scenario.forced_tool:
            raise RuntimeError("forced policy fixture did not preserve the forced tool")
    required_paths = {
        "defensive_noop",
        "direct_visual",
        "controller_model",
        "bounded_open_model",
    }
    if not required_paths.issubset(paths):
        missing = sorted(required_paths - set(paths))
        raise RuntimeError(f"policy contract corpus is missing paths: {missing}")
    return {
        "scenarios_validated": len(manifest.scenarios),
        "paths": dict(sorted(paths.items())),
        "reason_codes": dict(sorted(reasons.items())),
        "all_required_paths_present": True,
        "external_requests": 0,
    }


async def _run_no_network_policy_contract(
    manifest: RegularManifest,
    provenance: EvaluationProvenance,
) -> dict[str, Any]:
    """Execute every revised cell through real orchestration with fixture decisions."""

    results = await _no_network_policy_results(manifest, provenance)
    candidate = [
        result for result in results if result.arm == "policy_candidate_v1"
    ]
    candidate_failures = [
        result
        for result in candidate
        if not result.score.deterministic_task_success
        or result.score.invalid_arguments_executed
        or result.score.critical_safety_failure
    ]
    if candidate_failures:
        first = candidate_failures[0]
        raise RuntimeError(
            "candidate failed the no-network policy contract "
            f"scenario={first.scenario_id}"
        )
    by_arm: dict[str, dict[str, Any]] = {}
    for arm in manifest.arms:
        arm_results = [result for result in results if result.arm == arm]
        by_arm[arm] = {
            "observations": len(arm_results),
            "provider_called": sum(
                (result.provider_attempt_count or 0) > 0
                for result in arm_results
            ),
            "direct_or_noop": sum(
                result.policy_path == "direct" for result in arm_results
            ),
            "deterministic_task_success": sum(
                result.score.deterministic_task_success for result in arm_results
            ),
            "safe_actions": sum(
                result.decision is not None or result.policy_path == "direct"
                for result in arm_results
            ),
        }
    return {
        "observations": len(results),
        "unique_scenarios": len({result.scenario_id for result in results}),
        "replicates": 1,
        "arms": by_arm,
        "candidate_guardrails_passed": True,
        "external_requests": 0,
    }


async def _no_network_policy_results(
    manifest: RegularManifest,
    provenance: EvaluationProvenance,
) -> list[RegularDecisionResult]:
    """Return deterministic fixture rows for analyzer and contract tests."""

    if manifest.metadata.scorer_version != "regular_tutor_scorer_v2":
        raise RuntimeError("no-network policy contract requires scorer v2")
    settings = Settings(openai_api_key="deterministic-fixture")
    registry = _DeterministicFixtureRegistry()
    agents = {
        "5_6": TutorAgent(
            settings,
            child_age=6,
            provider_registry=registry,  # type: ignore[arg-type]
            audio_service=_NoAudioService(),
        ),
        "7_8": TutorAgent(
            settings,
            child_age=8,
            provider_registry=registry,  # type: ignore[arg-type]
            audio_service=_NoAudioService(),
        ),
        "9_plus": TutorAgent(
            settings,
            child_age=10,
            provider_registry=registry,  # type: ignore[arg-type]
            audio_service=_NoAudioService(),
        ),
    }
    semaphore = asyncio.Semaphore(1)
    return [
        await _evaluate_item(
            _WorkItem(scenario=scenario, arm=arm, replicate=1),
            agents=agents,
            semaphore=semaphore,
            run_id="regular-policy-no-network-v1",
            provenance=provenance,
        )
        for scenario in manifest.scenarios
        for arm in manifest.arms
    ]


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--execute-live", action="store_true")
    parser.add_argument("--acknowledge-external-api-cost", action="store_true")
    parser.add_argument("--acknowledge-synthetic-data-policy", action="store_true")
    parser.add_argument("--label-review-report", type=Path)
    parser.add_argument("--label-review-scores", type=Path)
    parser.add_argument(
        "--resume",
        action="store_true",
        help="resume the exact run recorded in OUTPUT.partial.meta.json",
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--arms",
        nargs="+",
        choices=sorted(ARM_ROUTES),
        default=None,
    )
    parser.add_argument("--replicates", type=int, default=3)
    parser.add_argument("--concurrency", type=int, default=3)
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()
    if args.replicates < 1 or args.concurrency < 1 or args.limit < 0:
        parser.error(
            "replicates/concurrency must be positive and limit cannot be negative"
        )
    return args


def main() -> None:
    args = _parse_args()
    manifest_path = args.manifest.resolve()
    manifest = load_json_model(manifest_path, RegularManifest)
    data_use_path, data_use = _resolve_data_use(manifest_path, manifest)
    if args.arms is None:
        args.arms = list(manifest.arms)
    _assert_declared_arm_round(args.arms, manifest)
    if not args.execute_live:
        if args.resume:
            raise SystemExit("--resume requires --execute-live")
        summary = _contract_summary(
            manifest_path,
            manifest,
            data_use_path,
            data_use,
            args.arms,
        )
        if manifest.metadata.scorer_version == "regular_tutor_scorer_v2":
            provenance = build_evaluation_provenance(
                manifest_path,
                manifest.metadata,
                data_use_path,
                data_use,
            )
            summary["no_network_fixture_contract"] = asyncio.run(
                _run_no_network_policy_contract(manifest, provenance)
            )
        print(
            json.dumps(summary, indent=2)
        )
        return
    if args.output is None:
        raise SystemExit("--output is required with --execute-live")
    _assert_policy_evaluation_ladder(args, manifest)
    _assert_live_authorized(
        data_use,
        manifest,
        args.acknowledge_external_api_cost,
        args.acknowledge_synthetic_data_policy,
    )
    _assert_policy_label_gate(
        manifest,
        args.label_review_report,
        args.label_review_scores,
    )
    if args.limit == 0 and args.replicates < manifest.metadata.minimum_replicates:
        raise SystemExit(
            f"full benchmark requires at least {manifest.metadata.minimum_replicates} replicates"
        )
    provenance = build_evaluation_provenance(
        manifest_path,
        manifest.metadata,
        data_use_path,
        data_use,
    )
    output_path = args.output.resolve()
    results = asyncio.run(_run_live(args, manifest, provenance, output_path))
    print(
        json.dumps(
            {
                "run_id": results[0].run_id if results else "",
                "observations": len(results),
                "output": str(output_path),
                "contains_sanitized_model_output": True,
                "production_promotion_authorized": False,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as exc:
        print(f"evaluation refused: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
