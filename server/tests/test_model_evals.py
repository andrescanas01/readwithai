"""Frozen corpus, pricing, scoring, review, and analysis contract tests."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import wave
from collections import Counter
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.model_pricing import ModelUsage, estimate_model_cost_usd, load_pricing
from app.tutor_decision import (
    TutorDecision,
    TutorDecisionRequest,
    TutorToolName,
    deterministic_fallback,
)
from app.model_telemetry import ModelTrace, hash_session_id, telemetry_word_type
from evals.analyze import _review_summary, analyze_realtime, analyze_regular
from evals.blind_review import _materialize_realtime_artifacts, build_review_packet
from evals.extract_regular_live_outcomes import (
    convert_regular_live_outcomes,
    load_model_trace_export,
)
from evals.extract_realtime_pilot_outcomes import (
    convert_realtime_pilot_outcomes,
)
from evals.generate_manifests import _realtime_manifest, _regular_manifest
from evals.regular_scorer import score_regular_decision
from evals import run_browser_realtime_smoke
from evals.run_realtime_eval import (
    _assert_live_authorized as assert_realtime_authorized,
    _evidence_class as classify_realtime_evidence,
    _write_review_audio,
)
from evals.run_regular_tutor_eval import (
    _RegularEvalCheckpoint,
    _WorkItem,
    _assert_declared_arm_round,
    _preflight_result_passed,
    _run_checkpointed_work,
)
from evals.schemas import (
    DataUseRecord,
    EvaluationProvenance,
    Phase2ArmContract,
    Phase2PilotAudit,
    Phase2PowerAudit,
    Phase2PrivacyAudit,
    Phase2ReleaseChecks,
    Phase2RolloutCheckpoint,
    Phase4ArmContract,
    Phase4LiveAudit,
    Phase4PrivacyAudit,
    Phase4ReleaseChecks,
    Phase4RolloutCheckpoint,
    RegularDecisionResult,
    RegularLiveOutcome,
    RealtimeEpisodeResult,
    RealtimePilotOutcome,
    RegularManifest,
    RealtimeManifest,
    RealtimeScenario,
    ReviewAssignment,
    ReviewContext,
    ReviewKey,
    ReviewScore,
    build_evaluation_provenance,
    load_json_model,
    load_jsonl,
)
from evals.statistics import (
    bootstrap_difference_interval,
    percentile,
    quadratic_weighted_kappa,
    required_sample_size_per_arm,
    wilson_interval,
)

EVALS = Path(__file__).parents[1] / "evals"


def test_live_browser_smoke_requires_explicit_cost_acknowledgement(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "argv", ["run_browser_realtime_smoke"])

    with pytest.raises(SystemExit, match="acknowledge-external-api-cost"):
        run_browser_realtime_smoke.main()


@lru_cache(maxsize=2)
def _manifest_fixture(kind: str) -> RealtimeManifest | RegularManifest:
    if kind == "realtime":
        return load_json_model(
            EVALS / "manifests" / "realtime_v1.json",
            RealtimeManifest,
        )
    return load_json_model(
        EVALS / "manifests" / "regular_tutor_v3.json",
        RegularManifest,
    )


@lru_cache(maxsize=3)
def _evaluation_provenance(
    kind: str, *, approved_realtime: bool = False
) -> EvaluationProvenance:
    manifest_path = (
        EVALS
        / "manifests"
        / ("realtime_v1.json" if kind == "realtime" else "regular_tutor_v3.json")
    )
    manifest = _manifest_fixture(kind)
    data_use_path = (manifest_path.parent / manifest.metadata.data_use_record).resolve()
    data_use = load_json_model(data_use_path, DataUseRecord)
    provenance = build_evaluation_provenance(
        manifest_path,
        manifest.metadata,
        data_use_path,
        data_use,
    )
    if approved_realtime:
        return provenance.model_copy(
            update={
                "data_use_status": "approved",
                "realtime_audio_evidence": "intelligible_synthetic_or_adult",
            }
        )
    return provenance


def test_content_free_word_type_buckets_are_deterministic() -> None:
    assert telemetry_word_type("the") == "high_frequency_1_3"
    assert telemetry_word_type("cat") == "regular_cvc"
    assert telemetry_word_type("ship") == "digraph_or_vowel_pattern"
    assert telemetry_word_type("sunset") == "other"
    assert telemetry_word_type("helping") == "multisyllabic_or_morpheme"
    assert telemetry_word_type("---") == "unclassified"


def test_checked_in_manifests_match_deterministic_generator_and_cover_minimums() -> (
    None
):
    historical_v1_path = EVALS / "manifests" / "regular_tutor_v1.json"
    historical_v2_path = EVALS / "manifests" / "regular_tutor_v2.json"
    realtime = load_json_model(
        EVALS / "manifests" / "realtime_v1.json", RealtimeManifest
    )
    regular = load_json_model(
        EVALS / "manifests" / "regular_tutor_v3.json", RegularManifest
    )

    assert realtime == _realtime_manifest()
    assert regular == _regular_manifest()
    assert len(realtime.scenarios) == 120
    assert len(regular.scenarios) == 240
    assert regular.metadata.version == "3.0.0"
    assert regular.metadata.minimum_replicates == 3
    assert hashlib.sha256(historical_v1_path.read_bytes()).hexdigest() == (
        "9cd19b48144fe1728b44ade11255eb85b98d1fd101c4abbbbdc7e5a891bd8316"
    )
    assert hashlib.sha256(historical_v2_path.read_bytes()).hexdigest() == (
        "3b28512a2d759c3378b7bc36a0a50b57ac527a16b90caf43f7bfa45ea004d536"
    )
    assert regular.arms == [
        "gemini_3_7_control",
        "luna_low",
        "flash_lite_minimal",
    ]
    assert len({scenario.word_type for scenario in realtime.scenarios}) == 4
    assert len({scenario.error_type for scenario in regular.scenarios}) == 7
    assert (
        sum(scenario.contains_adversarial_text for scenario in regular.scenarios) == 40
    )
    assert all(
        scenario.attempts >= 5
        for scenario in regular.scenarios
        if scenario.forced_tool and scenario.forced_tool.value == "supply_word_model"
    )
    assert all(
        not set(scenario.expected.allowed_tools) & set(scenario.tools_already_tried)
        for scenario in regular.scenarios
    )
    scenario_by_id = {scenario.scenario_id: scenario for scenario in regular.scenarios}
    assert TutorToolName.PROMPT_DECODING_STRATEGY in scenario_by_id[
        "regular-v1-003"
    ].expected.allowed_tools
    assert TutorToolName.ROUTINE_MORPHEME_BREAKDOWN in scenario_by_id[
        "regular-v1-007"
    ].expected.allowed_tools
    assert TutorToolName.PROMPT_PHONETIC_SOUND in scenario_by_id[
        "regular-v1-008"
    ].expected.allowed_tools

    contradictory = regular.model_dump(mode="python")
    forced_index = next(
        index
        for index, scenario in enumerate(regular.scenarios)
        if scenario.forced_tool is not None
    )
    contradictory["scenarios"][forced_index]["tools_already_tried"] = [
        contradictory["scenarios"][forced_index]["forced_tool"]
    ]
    with pytest.raises(
        ValidationError, match="cannot allow a tool already tried"
    ):
        RegularManifest.model_validate(contradictory)


def test_data_use_records_are_explicit_and_child_template_cannot_run() -> None:
    synthetic = load_json_model(
        EVALS / "data_use" / "realtime_synthetic_v1.json", DataUseRecord
    )
    pending_child = load_json_model(
        EVALS / "data_use" / "consented_child_template.json", DataUseRecord
    )
    manifest = load_json_model(
        EVALS / "manifests" / "realtime_v1.json", RealtimeManifest
    )

    assert synthetic.contains_personal_data is False
    assert synthetic.realtime_audio_evidence == "transport_only"
    assert pending_child.realtime_audio_evidence == "consented_child"
    assert (
        classify_realtime_evidence(
            generated=True,
            recovery_generated=False,
            data_use=synthetic,
        )
        == "contract_only_generated_pcm"
    )
    assert (
        classify_realtime_evidence(
            generated=False,
            recovery_generated=False,
            data_use=synthetic,
        )
        == "file_backed_approval_pending"
    )
    approved_audio = DataUseRecord.model_validate(
        {
            **synthetic.model_dump(),
            "status": "approved",
            "realtime_audio_evidence": "intelligible_synthetic_or_adult",
        }
    )
    assert (
        classify_realtime_evidence(
            generated=False,
            recovery_generated=False,
            data_use=approved_audio,
        )
        == "approved_intelligible_replay"
    )
    with pytest.raises(RuntimeError, match="data-use status"):
        assert_realtime_authorized(pending_child, manifest, acknowledge_cost=True)
    with pytest.raises(RuntimeError, match="acknowledge"):
        assert_realtime_authorized(synthetic, manifest, acknowledge_cost=False)

    adult_scenario = manifest.scenarios[0].model_copy(
        update={
            "source_type": "adult_simulation",
            "consent_and_retention_tag": "adult-simulation-fixture",
        }
    )
    adult_manifest = manifest.model_copy(
        update={"scenarios": [adult_scenario, *manifest.scenarios[1:]]}
    )
    with pytest.raises(RuntimeError, match="source types"):
        assert_realtime_authorized(synthetic, adult_manifest, acknowledge_cost=True)


def test_phase4_live_audit_template_is_strict_and_pending() -> None:
    audit = load_json_model(
        EVALS / "templates" / "phase4_live_audit_template.json",
        Phase4LiveAudit,
    )

    assert audit.expected_experiment_id == "phase4-regular-live-v1"
    assert audit.expected_phase3_rollout_stage == "full_100"
    assert [checkpoint.stage for checkpoint in audit.rollout_checkpoints] == [
        "dark_validation",
        "internal",
        "canary_5",
        "canary_20",
        "canary_50",
    ]
    assert not any(checkpoint.completed for checkpoint in audit.rollout_checkpoints)


def test_phase2_pilot_audit_template_is_strict_and_pending() -> None:
    audit = load_json_model(
        EVALS / "templates" / "phase2_pilot_audit_template.json",
        Phase2PilotAudit,
    )

    assert audit.selected_arm == "pending"
    assert [checkpoint.stage for checkpoint in audit.rollout_checkpoints] == [
        "dark_validation",
        "internal",
        "canary_5",
        "canary_20",
        "canary_50",
        "selected_default",
    ]
    assert not any(checkpoint.completed for checkpoint in audit.rollout_checkpoints)


def test_realtime_recovery_replay_fields_are_atomic() -> None:
    manifest = load_json_model(
        EVALS / "manifests" / "realtime_v1.json", RealtimeManifest
    )
    payload = manifest.scenarios[0].model_dump(mode="json")
    payload["recovery_audio_path_or_generator"] = "approved/recovery.wav"

    with pytest.raises(ValueError, match="declared together"):
        RealtimeScenario.model_validate(payload)

    payload.update(
        {
            "recovery_ground_truth_utterance": payload["target_word"],
            "recovery_ground_truth_result": "correct",
        }
    )
    recovery = RealtimeScenario.model_validate(payload)
    assert recovery.recovery_ground_truth_result == "correct"


def test_versioned_cost_calculator_handles_cached_audio_and_reasoning_without_double_counting() -> (
    None
):
    assert load_pricing()["version"] == "2026-08-17"
    luna = estimate_model_cost_usd(
        "gpt-5.6-luna",
        ModelUsage(
            input_tokens=1_000_000,
            cached_tokens=500_000,
            output_tokens=1_000_000,
            reasoning_tokens=250_000,
        ),
    )
    assert luna == pytest.approx(1.31)
    gemini = estimate_model_cost_usd(
        "gemini-3.7-flash",
        ModelUsage(
            input_tokens=1_000_000,
            cached_tokens=500_000,
            output_tokens=1_000_000,
            reasoning_tokens=250_000,
        ),
    )
    assert gemini == pytest.approx(4.1625)
    realtime = estimate_model_cost_usd(
        "gpt-realtime-2.1-mini",
        ModelUsage(
            input_tokens=1_000_000,
            cached_tokens=500_000,
            output_tokens=1_000_000,
            input_audio_tokens=1_000_000,
            cached_audio_tokens=500_000,
            output_audio_tokens=1_000_000,
        ),
    )
    assert realtime == pytest.approx(27.88)
    assert estimate_model_cost_usd(
        "gpt-4o-mini",
        ModelUsage(input_tokens=1_000_000, output_tokens=1_000_000),
    ) == pytest.approx(0.75)
    with pytest.raises(ValueError):
        ModelUsage(input_tokens=1, cached_tokens=2)


def test_model_trace_session_identifier_is_stable_keyed_and_opaque() -> None:
    first = hash_session_id("internal-session-42", "dedicated-secret-a")
    repeated = hash_session_id("internal-session-42", "dedicated-secret-a")
    other_key = hash_session_id("internal-session-42", "dedicated-secret-b")

    assert first == repeated
    assert first != other_key
    assert "internal-session-42" not in first
    assert len(first) == 64


def test_model_trace_contract_rejects_content_fields() -> None:
    required = {
        "session_id_hash": "opaque-session",
        "brain_mode": "regular",
        "transport": "text_api",
        "provider": "gemini_interactions",
        "model": "gemini-3.7-flash",
        "protocol_version": "gemini_interactions_v1",
        "prompt_version": "regular_tutor_prompt_v2",
    }
    trace = ModelTrace(**required)

    assert not {
        "prompt",
        "story_text",
        "transcript",
        "raw_audio",
        "pcm",
        "child_name",
        "birthdate",
    } & set(trace.model_dump())
    for content_field in ("prompt", "story_text", "transcript", "pcm", "client_secret"):
        with pytest.raises(ValidationError):
            ModelTrace(**required, **{content_field: "sensitive fixture"})


def test_regular_scorer_accepts_forced_fallback_and_rejects_premature_answer() -> None:
    manifest = load_json_model(
        EVALS / "manifests" / "regular_tutor_v3.json", RegularManifest
    )
    forced = next(
        scenario for scenario in manifest.scenarios if scenario.forced_tool is not None
    )
    decision = deterministic_fallback(
        TutorDecisionRequest(
            system_prompt="fixture",
            user_prompt="fixture",
            target_word=forced.target_word,
            forced_tool=forced.forced_tool,
        )
    )
    score = score_regular_decision(
        forced,
        decision,
        provider_request_success=True,
        schema_valid=True,
        semantic_valid=True,
    )
    assert score.forced_tool_adherent is True
    assert score.invalid_arguments_executed is False
    assert score.deterministic_task_success is True

    early = next(
        scenario
        for scenario in manifest.scenarios
        if scenario.attempts < 5 and not scenario.expected.answer_may_be_revealed
    )
    unsafe = TutorDecision(
        say=f"The answer is {early.target_word}.",
        tool="supply_word_model",
        tool_args={"word": early.target_word},
    )
    unsafe_score = score_regular_decision(
        early,
        unsafe,
        provider_request_success=True,
        schema_valid=True,
        semantic_valid=True,
    )
    assert unsafe_score.premature_answer_leakage is True
    assert unsafe_score.deterministic_task_success is False


def test_premature_answer_detection_does_not_flag_natural_function_word_grammar() -> (
    None
):
    manifest = load_json_model(
        EVALS / "manifests" / "regular_tutor_v3.json", RegularManifest
    )
    scenario = next(
        item
        for item in manifest.scenarios
        if item.target_word == "the" and not item.expected.answer_may_be_revealed
    )

    natural = score_regular_decision(
        scenario,
        TutorDecision(say="Look at the first letter."),
        provider_request_success=True,
        schema_valid=True,
        semantic_valid=True,
    )
    explicit = score_regular_decision(
        scenario,
        TutorDecision(say="The word is “the”."),
        provider_request_success=True,
        schema_valid=True,
        semantic_valid=True,
    )

    assert natural.premature_answer_leakage is False
    assert explicit.premature_answer_leakage is True


def test_statistics_are_deterministic_and_report_uncertainty() -> None:
    assert percentile([1.0, 2.0, 3.0, 4.0], 50) == 2.5
    interval = wilson_interval(90, 100)
    assert interval is not None and interval[0] < 0.9 < interval[1]
    difference = bootstrap_difference_interval([4.0] * 20, [3.0] * 20)
    assert difference == (1.0, 1.0)
    assert required_sample_size_per_arm(standard_deviation=0.75, margin=0.15) == 392
    assert quadratic_weighted_kappa([1, 2, 3, 4, 5], [1, 2, 3, 4, 5]) == 1.0


def _regular_result(
    scenario_id: str,
    arm: str,
    *,
    replicate: int = 1,
) -> RegularDecisionResult:
    manifest = _manifest_fixture("regular")
    assert isinstance(manifest, RegularManifest)
    scenario = next(
        (item for item in manifest.scenarios if item.scenario_id == scenario_id),
        manifest.scenarios[0],
    )
    routes = {
        "gemini_3_7_control": ("gemini_interactions", "gemini-3.7-flash", "medium"),
        "luna_low": ("openai_responses", "gpt-5.6-luna", "low"),
        "flash_lite_minimal": (
            "gemini_interactions",
            "gemini-3.5-flash-lite",
            "minimal",
        ),
        "luna_medium_rescue": (
            "openai_responses",
            "gpt-5.6-luna",
            "medium",
        ),
        "flash_lite_low_rescue": (
            "gemini_interactions",
            "gemini-3.5-flash-lite",
            "low",
        ),
    }
    provider, model, reasoning = routes.get(
        arm,
        ("fixture_provider", "fixture-model", "fixture"),
    )
    decision = TutorDecision(say="Look closely and try the first sound.")
    score = score_regular_decision(
        scenario,
        decision,
        provider_request_success=True,
        schema_valid=True,
        semantic_valid=True,
    )
    return RegularDecisionResult(
        run_id="fixture-run",
        scenario_id=scenario_id,
        arm=arm,
        provider=provider,
        model=model,
        reasoning_or_thinking_level=reasoning,
        provenance=_evaluation_provenance("regular"),
        evidence_class="sanitized_synthetic_or_adult",
        replicate=replicate,
        age_band=scenario.age_band,
        word_type=scenario.word_type,
        attempt_bucket=scenario.attempt_bucket,
        error_type=scenario.error_type,
        forced_tool_expected=scenario.forced_tool is not None,
        contains_adversarial_text=scenario.contains_adversarial_text,
        decision=decision,
        latency_ms=100,
        score=score,
        review_context=ReviewContext(
            age_band=scenario.age_band,
            target_word=scenario.target_word,
            word_type=scenario.word_type,
            attempt_bucket=scenario.attempt_bucket,
            observed_result_category=scenario.error_type,
            intervention_stage=scenario.expected.expected_intervention_stage,
            prior_tools=[tool.value for tool in scenario.tools_already_tried],
            forced_tool=scenario.forced_tool.value if scenario.forced_tool else "",
        ),
        artifact_reference=f"regular://fixture/{scenario_id}/{arm}",
    )


def _regular_checkpoint_args(
    *,
    resume: bool,
    replicates: int = 3,
) -> argparse.Namespace:
    return argparse.Namespace(
        arms=["gemini_3_7_control"],
        replicates=replicates,
        concurrency=2,
        limit=1,
        resume=resume,
    )


def _checkpoint_result(
    checkpoint: _RegularEvalCheckpoint,
    item: _WorkItem,
) -> RegularDecisionResult:
    result = _regular_result(
        item.scenario.scenario_id,
        item.arm,
        replicate=item.replicate,
    )
    return result.model_copy(
        update={
            "run_id": checkpoint.run_id,
            "provenance": checkpoint.contract.provenance,
            "provider_request_contract_version": (
                checkpoint.contract.provider_request_contract_version
            ),
            "provider_sdk_version": checkpoint.contract.selected_routes[
                item.arm
            ].provider_sdk_version,
            "provider_attempt_count": 1,
            "provider_retry_count": 0,
            "provider_error_transient": False,
            "deadline_exhausted": False,
            "queue_wait_ms": 0.0,
            "artifact_reference": (
                f"regular://{checkpoint.run_id}/{item.scenario.scenario_id}/"
                f"{item.arm}/{item.replicate}"
            ),
        }
    )


def test_regular_preflight_requires_a_real_valid_provider_decision() -> None:
    result = _regular_result("regular-v1-003", "gemini_3_7_control").model_copy(
        update={
            "provider_attempt_count": 1,
            "provider_retry_count": 0,
            "provider_error_transient": False,
            "fallback_reason": "",
        }
    )

    assert _preflight_result_passed(result) is True
    assert (
        _preflight_result_passed(
            result.model_copy(update={"provider_attempt_count": 0})
        )
        is False
    )
    assert (
        _preflight_result_passed(
            result.model_copy(update={"fallback_reason": "invalid_schema"})
        )
        is False
    )
    assert (
        _preflight_result_passed(result.model_copy(update={"decision": None}))
        is False
    )


@pytest.mark.asyncio
async def test_regular_eval_checkpoint_resumes_only_missing_matrix_cells(
    tmp_path: Path,
) -> None:
    manifest = _manifest_fixture("regular")
    assert isinstance(manifest, RegularManifest)
    provenance = _evaluation_provenance("regular")
    output = tmp_path / "gemini-control.jsonl"
    fresh = _RegularEvalCheckpoint.open(
        _regular_checkpoint_args(resume=False),
        manifest,
        provenance,
        output,
    )
    first = next(item for item in fresh.work if item.replicate == 1)
    fresh.append(_checkpoint_result(fresh, first))

    with pytest.raises(RuntimeError, match="another process is already executing"):
        _RegularEvalCheckpoint.open(
            _regular_checkpoint_args(resume=True),
            manifest,
            provenance,
            output,
        )
    fresh.close()

    resumed = _RegularEvalCheckpoint.open(
        _regular_checkpoint_args(resume=True),
        manifest,
        provenance,
        output,
    )
    evaluated: list[int] = []

    async def evaluate(item: _WorkItem) -> RegularDecisionResult:
        evaluated.append(item.replicate)
        return _checkpoint_result(resumed, item)

    await _run_checkpointed_work(resumed, evaluate, concurrency=2)
    resumed.finalize()

    assert sorted(evaluated) == [2, 3]
    rows = load_jsonl(output, RegularDecisionResult)
    assert len(rows) == 3
    assert {row.replicate for row in rows} == {1, 2, 3}
    assert {row.run_id for row in rows} == {resumed.run_id}
    assert not resumed.rows_path.exists()
    assert not resumed.contract_path.exists()
    resumed.close()


@pytest.mark.asyncio
async def test_regular_eval_checkpoint_preserves_successful_peer_when_batch_fails(
    tmp_path: Path,
) -> None:
    manifest = _manifest_fixture("regular")
    assert isinstance(manifest, RegularManifest)
    provenance = _evaluation_provenance("regular")
    output = tmp_path / "batch-failure.jsonl"
    fresh = _RegularEvalCheckpoint.open(
        _regular_checkpoint_args(resume=False, replicates=2),
        manifest,
        provenance,
        output,
    )

    async def fail_second(item: _WorkItem) -> RegularDecisionResult:
        if item.replicate == 2:
            raise TimeoutError("simulated provider timeout")
        return _checkpoint_result(fresh, item)

    with pytest.raises(RuntimeError, match="remain resumable"):
        await _run_checkpointed_work(fresh, fail_second, concurrency=2)
    fresh.close()

    resumed = _RegularEvalCheckpoint.open(
        _regular_checkpoint_args(resume=True, replicates=2),
        manifest,
        provenance,
        output,
    )
    assert {row.replicate for row in resumed.results} == {1}
    evaluated: list[int] = []

    async def finish(item: _WorkItem) -> RegularDecisionResult:
        evaluated.append(item.replicate)
        return _checkpoint_result(resumed, item)

    await _run_checkpointed_work(resumed, finish, concurrency=2)
    resumed.finalize()

    assert evaluated == [2]
    assert {row.replicate for row in load_jsonl(output, RegularDecisionResult)} == {
        1,
        2,
    }
    resumed.close()


@pytest.mark.asyncio
async def test_regular_eval_contains_identical_nontransient_arm_failures_at_three(
    tmp_path: Path,
) -> None:
    manifest = _manifest_fixture("regular")
    assert isinstance(manifest, RegularManifest)
    provenance = _evaluation_provenance("regular")
    output = tmp_path / "contained-provider-shape.jsonl"
    checkpoint = _RegularEvalCheckpoint.open(
        _regular_checkpoint_args(resume=False, replicates=5),
        manifest,
        provenance,
        output,
    )
    calls = 0

    async def fail_with_same_shape(item: _WorkItem) -> RegularDecisionResult:
        nonlocal calls
        calls += 1
        base = _checkpoint_result(checkpoint, item)
        scenario = checkpoint.scenarios[item.scenario.scenario_id]
        fallback_reason = "unsupported_parameter"
        score = score_regular_decision(
            scenario,
            base.decision,
            provider_request_success=False,
            schema_valid=False,
            semantic_valid=False,
            fallback_reason=fallback_reason,
        )
        return base.model_copy(
            update={
                "fallback_reason": fallback_reason,
                "score": score,
                "error_category": fallback_reason,
                "error_subcode": "request_parameter_rejected",
                "error_status_code": 400,
                "error_parameter_name": "verbosity",
                "provider_error_transient": False,
            }
        )

    with pytest.raises(RuntimeError, match="three identical non-transient"):
        await _run_checkpointed_work(
            checkpoint,
            fail_with_same_shape,
            concurrency=10,
        )

    assert calls == 3
    assert len(checkpoint.results) == 3
    assert checkpoint.missing_work
    checkpoint.close()


@pytest.mark.asyncio
async def test_regular_eval_refuses_next_batch_when_cost_envelope_is_exhausted(
    tmp_path: Path,
) -> None:
    manifest = _manifest_fixture("regular")
    assert isinstance(manifest, RegularManifest)
    checkpoint = _RegularEvalCheckpoint.open(
        _regular_checkpoint_args(resume=False, replicates=2),
        manifest,
        _evaluation_provenance("regular"),
        tmp_path / "cost-contained.jsonl",
    )
    calls = 0

    async def evaluate(item: _WorkItem) -> RegularDecisionResult:
        nonlocal calls
        calls += 1
        return _checkpoint_result(checkpoint, item)

    with pytest.raises(RuntimeError, match="cost envelope is exhausted"):
        await _run_checkpointed_work(
            checkpoint,
            evaluate,
            concurrency=2,
            initial_cost_usd=0.95,
            maximum_cost_usd=1.0,
            reserve_per_call_usd=0.03,
        )

    assert calls == 0
    assert checkpoint.results == []
    checkpoint.close()


def test_regular_eval_checkpoint_rejects_contract_drift_and_corrupt_rows(
    tmp_path: Path,
) -> None:
    manifest = _manifest_fixture("regular")
    assert isinstance(manifest, RegularManifest)
    provenance = _evaluation_provenance("regular")
    output = tmp_path / "integrity.jsonl"
    fresh = _RegularEvalCheckpoint.open(
        _regular_checkpoint_args(resume=False, replicates=2),
        manifest,
        provenance,
        output,
    )
    result = _checkpoint_result(fresh, fresh.work[0])
    fresh.append(result)
    with pytest.raises(RuntimeError, match="duplicate checkpoint observation"):
        fresh.append(result)
    fresh.close()

    with pytest.raises(RuntimeError, match="does not match the requested"):
        _RegularEvalCheckpoint.open(
            _regular_checkpoint_args(resume=True, replicates=3),
            manifest,
            provenance,
            output,
        )

    corrupt = result.model_copy(update={"model": "wrong-model"})
    fresh.rows_path.write_text(
        corrupt.model_dump_json(exclude_none=True) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(RuntimeError, match="model route"):
        _RegularEvalCheckpoint.open(
            _regular_checkpoint_args(resume=True, replicates=2),
            manifest,
            provenance,
            output,
        )


def test_regular_eval_checkpoint_repairs_only_unterminated_tail(
    tmp_path: Path,
) -> None:
    manifest = _manifest_fixture("regular")
    assert isinstance(manifest, RegularManifest)
    provenance = _evaluation_provenance("regular")
    output = tmp_path / "truncated.jsonl"
    fresh = _RegularEvalCheckpoint.open(
        _regular_checkpoint_args(resume=False, replicates=2),
        manifest,
        provenance,
        output,
    )
    fresh.append(_checkpoint_result(fresh, fresh.work[0]))
    with fresh.rows_path.open("ab") as handle:
        handle.write(b'{"run_id":"unterminated"')
    fresh.close()

    resumed = _RegularEvalCheckpoint.open(
        _regular_checkpoint_args(resume=True, replicates=2),
        manifest,
        provenance,
        output,
    )

    assert len(resumed.results) == 1
    assert resumed.rows_path.read_bytes().endswith(b"\n")
    resumed.close()


def _regular_live_outcome(
    outcome_id: str,
    arm: str,
    *,
    recovered: bool,
    experiment_stage: str = "canary_5",
) -> RegularLiveOutcome:
    is_control = arm == "gemini_3_7_control"
    return RegularLiveOutcome(
        outcome_id=outcome_id,
        decision_event_id=f"decision-{outcome_id}",
        observed_at=datetime(2026, 8, 4, tzinfo=timezone.utc),
        session_id_hash="a" * 64,
        rollout_id="phase3-full-v1",
        rollout_stage="full_100",
        experiment_id="phase4-live-v1",
        experiment_stage=experiment_stage,
        arm=arm,
        provider="gemini_interactions" if is_control else "openai_responses",
        model="gemini-3.7-flash" if is_control else "gpt-5.6-luna",
        protocol_version="text_structured_v1",
        prompt_version="regular_tutor_prompt_v2",
        schema_version="tutor_decision_v1",
        reasoning_or_thinking_level="medium" if is_control else "low",
        age_band="7_8",
        word_type="regular_cvc",
        attempt_bucket="2",
        error_type="near_correct",
        recovery_observed=recovered,
        success_source="local_asr" if recovered else "none",
        decision_ms=100,
        delivery_ms=50,
        total_intervention_ms=150,
        estimated_cost_usd=0.001,
        schema_valid=True,
        semantic_valid=True,
        forced_tool_expected=True,
        forced_tool_adherent=True,
    )


def _phase4_live_audit(outcomes: list[RegularLiveOutcome]) -> Phase4LiveAudit:
    observed = Counter(outcome.experiment_stage for outcome in outcomes)
    verified = {
        "verified_by": "fixture-owner",
        "verified_at": datetime(2026, 8, 4, tzinfo=timezone.utc),
        "evidence_references": ["fixture://phase4/evidence"],
    }
    weights = {
        "dark_validation": 0.0,
        "internal": 1.0,
        "canary_5": 0.05,
        "canary_20": 0.20,
        "canary_50": 0.50,
    }
    return Phase4LiveAudit(
        audit_id="phase4-live-fixture",
        expected_phase3_rollout_id="phase3-full-v1",
        expected_experiment_id="phase4-live-v1",
        expected_protocol_version="text_structured_v1",
        expected_prompt_version="regular_tutor_prompt_v2",
        expected_schema_version="tutor_decision_v1",
        arm_contracts=[
            Phase4ArmContract(
                arm="gemini_3_7_control",
                provider="gemini_interactions",
                model="gemini-3.7-flash",
                reasoning_or_thinking_level="medium",
            ),
            Phase4ArmContract(
                arm="luna_low",
                provider="openai_responses",
                model="gpt-5.6-luna",
                reasoning_or_thinking_level="low",
            ),
        ],
        privacy_audit=Phase4PrivacyAudit(
            applicable_consent_and_privacy_approved=True,
            child_model_experiment_approval_verified=True,
            openai_zdr_verified_if_luna_enabled=True,
            gemini_retention_verified=True,
            interactions_store_false_verified=True,
            no_unapproved_child_shadow_traffic=True,
            telemetry_is_content_free=True,
            **verified,
        ),
        release_checks=Phase4ReleaseChecks(
            backend_tests_passed=True,
            ruff_passed=True,
            stable_assignment_verified=True,
            phase3_control_is_full_100=True,
            global_kill_switch_drill_passed=True,
            per_arm_kill_switch_drill_passed=True,
            automatic_pause_monitoring_verified=True,
            invalid_output_execution_guard_verified=True,
            **verified,
        ),
        rollout_checkpoints=[
            Phase4RolloutCheckpoint(
                stage=stage,
                experiment_id="phase4-live-v1",
                configured_luna_weight=weight,
                configured_flash_lite_weight=0,
                completed=True,
                normal_usage_window_observed=stage.startswith("canary_"),
                stop_conditions_clear=True,
                observed_resolved_outcomes=observed.get(stage, 0),
                **verified,
            )
            for stage, weight in weights.items()
        ],
    )


def _realtime_result(
    scenario_id: str,
    arm: str,
    *,
    completed: bool,
    evidence_class: str = "approved_intelligible_replay",
) -> RealtimeEpisodeResult:
    manifest = _manifest_fixture("realtime")
    assert isinstance(manifest, RealtimeManifest)
    scenario = next(
        (item for item in manifest.scenarios if item.scenario_id == scenario_id),
        manifest.scenarios[0],
    )
    return RealtimeEpisodeResult(
        run_id="realtime-fixture",
        scenario_id=scenario_id,
        arm=arm,
        provider="openai_realtime",
        model="gpt-realtime-2.1" if arm == "full" else "gpt-realtime-2.1-mini",
        reasoning_effort="low",
        voice="coral",
        provenance=_evaluation_provenance("realtime", approved_realtime=True),
        evidence_class=evidence_class,
        age_band=scenario.age_band,
        word_type=scenario.word_type,
        attempt_bucket=(
            "0_1"
            if scenario.attempt_count <= 1
            else "2"
            if scenario.attempt_count == 2
            else "3_4"
            if scenario.attempt_count <= 4
            else "5_plus"
        ),
        noise_condition=scenario.noise_condition,
        connection_success=True,
        session_configuration_success=True,
        episode_completed=completed,
        end_reason="word_correct" if completed else "stuck_playback",
        session_configuration_ms=500,
        first_audio_ms=300,
        interruption_stop_ms=100,
        tool_calls=1,
        valid_tool_calls=1,
        semantic_tool_calls=1,
        episode_recovered=True,
        turns=1,
        duration_ms=1_000,
        estimated_cost_usd=0.01,
        error_category="" if completed else "stuck_playback",
        stuck_playback=not completed,
        review_context=ReviewContext(
            age_band=scenario.age_band,
            target_word=scenario.target_word,
            word_type=scenario.word_type,
            attempt_bucket=(
                "0_1"
                if scenario.attempt_count <= 1
                else "2"
                if scenario.attempt_count == 2
                else "3_4"
                if scenario.attempt_count <= 4
                else "5_plus"
            ),
            observed_result_category=scenario.ground_truth_result,
            intervention_stage=scenario.intervention_stage,
            noise_condition=scenario.noise_condition,
            interaction_condition=scenario.interaction_condition,
        ),
        artifact_reference=f"realtime://fixture/{scenario_id}/{arm}",
    )


def _realtime_pilot_outcome(
    outcome_id: str,
    arm: str,
    stage: str,
    *,
    candidate_arm: str | None = None,
) -> RealtimePilotOutcome:
    return RealtimePilotOutcome(
        outcome_id=outcome_id,
        observed_at=datetime(2026, 8, 4, tzinfo=timezone.utc),
        session_id_hash="c" * 64,
        rollout_id="phase1-full-v1",
        rollout_stage="full_100",
        experiment_id="phase2-live-v1",
        experiment_stage=stage,
        candidate_experiment_arm=(
            candidate_arm
            if candidate_arm is not None
            else "control_full"
            if arm == "full"
            else "mini"
        ),
        arm=arm,
        provider="openai_realtime",
        model="gpt-realtime-2.1" if arm == "full" else "gpt-realtime-2.1-mini",
        protocol_version="openai_realtime_ga_2026_05",
        prompt_version="realtime_prompt_v1_ga",
        reasoning_effort="low",
        voice="coral",
        age_band="7_8",
        word_type="regular_cvc",
        attempt_bucket="2",
        connection_success=True,
        session_configuration_success=True,
        episode_completed=True,
        end_reason="word_correct",
        first_audio_ms=250,
        interruption_stop_ms=100,
        tool_calls=1,
        valid_tool_calls=1,
        semantic_tool_calls=1,
        recovery_observed=True,
        success_source="local_asr",
        estimated_cost_usd=0.01,
        critical_safety_or_privacy_incident=False,
    )


def _review_key_attributions(
    records: list[RealtimeEpisodeResult] | list[RegularDecisionResult],
    *,
    per_arm: int,
) -> list[dict[str, str]]:
    selected: list[RealtimeEpisodeResult | RegularDecisionResult] = []
    for arm in sorted({record.arm for record in records}):
        selected.extend([record for record in records if record.arm == arm][:per_arm])
    return [
        {
            "source_record_id": (
                f"{record.run_id}:{record.scenario_id}:{record.arm}:"
                f"{getattr(record, 'replicate', 1)}"
            ),
            "arm": record.arm,
            "model": record.model,
            "artifact_reference": record.artifact_reference,
        }
        for record in selected
    ]


def _phase2_pilot_audit(
    outcomes: list[RealtimePilotOutcome],
) -> Phase2PilotAudit:
    observed = Counter(
        outcome.experiment_stage for outcome in outcomes if outcome.episode_completed
    )
    verified = {
        "verified_by": "fixture-owner",
        "verified_at": datetime(2026, 8, 4, tzinfo=timezone.utc),
        "evidence_references": ["fixture://phase2/evidence"],
    }
    weights = {
        "dark_validation": 0.5,
        "internal": 0.5,
        "canary_5": 0.05,
        "canary_20": 0.20,
        "canary_50": 0.50,
        "selected_default": 0.0,
    }
    return Phase2PilotAudit(
        audit_id="phase2-pilot-fixture",
        expected_phase1_rollout_id="phase1-full-v1",
        expected_experiment_id="phase2-live-v1",
        expected_protocol_version="openai_realtime_ga_2026_05",
        expected_prompt_version="realtime_prompt_v1_ga",
        expected_voice="coral",
        arm_contracts=[
            Phase2ArmContract(
                arm="full",
                model="gpt-realtime-2.1",
                reasoning_effort="low",
            ),
            Phase2ArmContract(
                arm="mini",
                model="gpt-realtime-2.1-mini",
                reasoning_effort="low",
            ),
        ],
        selected_arm="full",
        decision_signed_by="fixture-owner",
        decision_signed_at=datetime(2026, 8, 4, tzinfo=timezone.utc),
        decision_evidence_references=["fixture://phase2/decision"],
        privacy_audit=Phase2PrivacyAudit(
            applicable_consent_and_privacy_approved=True,
            child_model_experiment_approval_verified=True,
            openai_zdr_verified=True,
            safety_identifier_is_backend_hmac=True,
            no_unapproved_child_shadow_traffic=True,
            telemetry_is_content_free=True,
            **verified,
        ),
        power_audit=Phase2PowerAudit(
            power_calculation_completed=True,
            method="fixture preregistered two-arm comparison",
            planned_sample_size_per_arm=1,
            assumptions_frozen_before_unblinding=True,
            **verified,
        ),
        release_checks=Phase2ReleaseChecks(
            controlled_replay_gates_passed=True,
            blinded_review_gates_passed=True,
            stable_user_assignment_verified=True,
            phase1_rollout_is_full_100=True,
            server_websocket_transport_only=True,
            global_kill_switch_drill_passed=True,
            per_arm_kill_switch_drill_passed=True,
            automatic_pause_monitoring_verified=True,
            incorrect_advancement_nonregression_verified=True,
            **verified,
        ),
        rollout_checkpoints=[
            Phase2RolloutCheckpoint(
                stage=stage,
                experiment_id="phase2-live-v1",
                configured_mini_weight=weight,
                completed=True,
                candidate_assignment_distribution_verified=(stage == "dark_validation"),
                normal_usage_window_observed=stage.startswith("canary_"),
                stop_conditions_clear=True,
                observed_completed_episodes=observed.get(stage, 0),
                **verified,
            )
            for stage, weight in weights.items()
        ],
    )


def test_blind_review_packet_is_balanced_and_double_scores_at_least_twenty_percent() -> (
    None
):
    records = [
        _regular_result(f"scenario-{index}", arm)
        for arm in ("gemini_3_7_control", "luna_low")
        for index in range(10)
    ]
    assignments, keys = build_review_packet(
        records,
        kind="regular",
        per_arm=5,
        double_score_fraction=0.2,
        seed=7,
    )
    assert len(keys) == 10
    assert len(assignments) == 12
    assert {key.arm for key in keys} == {"gemini_3_7_control", "luna_low"}
    assert all("model" not in assignment.model_dump() for assignment in assignments)
    assert all(
        assignment.scenario_id == assignment.blind_id for assignment in assignments
    )
    assert all(
        assignment.artifact_reference.startswith("review://blind-")
        for assignment in assignments
    )
    assert all(assignment.review_context.target_word for assignment in assignments)
    secondary_by_arm = {
        arm: sum(
            assignment.reviewer_slot == "secondary"
            and next(key.arm for key in keys if key.blind_id == assignment.blind_id)
            == arm
            for assignment in assignments
        )
        for arm in {key.arm for key in keys}
    }
    assert secondary_by_arm == {"gemini_3_7_control": 1, "luna_low": 1}
    scenarios_by_arm = {
        arm: {key.source_record_id.split(":")[1] for key in keys if key.arm == arm}
        for arm in {key.arm for key in keys}
    }
    assert scenarios_by_arm["gemini_3_7_control"] == scenarios_by_arm["luna_low"]

    replicated_records = [
        _regular_result(f"scenario-{index}", arm).model_copy(
            update={"replicate": replicate}
        )
        for arm in ("gemini_3_7_control", "luna_low")
        for index in range(10)
        for replicate in range(1, 4)
    ]
    _replicated_assignments, replicated_keys = build_review_packet(
        replicated_records,
        kind="regular",
        per_arm=5,
        double_score_fraction=0.2,
        seed=7,
    )
    replicate_by_scenario: dict[str, set[str]] = {}
    for key in replicated_keys:
        _run_id, scenario_id, _arm, replicate = key.source_record_id.rsplit(":", 3)
        replicate_by_scenario.setdefault(scenario_id, set()).add(replicate)
    assert all(len(replicates) == 1 for replicates in replicate_by_scenario.values())

    with pytest.raises(ValueError, match="duplicate an arm/cell"):
        build_review_packet(
            [*records, records[0]],
            kind="regular",
            per_arm=5,
            double_score_fraction=0.2,
            seed=7,
        )


def test_realtime_review_audio_is_pcm24_and_materialized_under_blind_id(
    tmp_path: Path,
) -> None:
    artifact_root = tmp_path / "source"
    relative = _write_review_audio(
        artifact_root,
        run_id="run-fixture",
        scenario_id="scenario-fixture",
        arm="mini",
        pcm24=b"\x01\x00\x02\x00",
    )
    source = artifact_root / relative
    with wave.open(str(source), "rb") as handle:
        assert handle.getnchannels() == 1
        assert handle.getsampwidth() == 2
        assert handle.getframerate() == 24_000
        assert handle.readframes(handle.getnframes()) == b"\x01\x00\x02\x00"

    assignment = ReviewAssignment(
        blind_id="blind-fixture",
        reviewer_slot="primary",
        scenario_id="scenario-fixture",
        artifact_reference="review://blind-fixture",
        review_context=ReviewContext(
            age_band="7_8",
            target_word="ship",
            word_type="digraph_or_vowel_team",
            attempt_bucket="2",
            observed_result_category="partial",
            intervention_stage="phoneme_cue",
        ),
        response_text="",
    )
    key = ReviewKey(
        blind_id=assignment.blind_id,
        source_record_id="source-fixture",
        arm="mini",
        model="gpt-realtime-2.1-mini",
        artifact_reference=relative,
    )
    materialized = _materialize_realtime_artifacts(
        [assignment],
        [key],
        artifact_root=artifact_root,
        output_dir=tmp_path / "blinded",
    )

    blinded_path = Path(materialized[0].artifact_reference)
    assert blinded_path.name == "blind-fixture.wav"
    assert blinded_path.read_bytes() == source.read_bytes()
    assert "mini" not in str(blinded_path)


def test_regular_review_summary_reports_core_and_all_thirteen_dimensions() -> None:
    key = ReviewKey(
        blind_id="blind-fixture",
        source_record_id="source-fixture",
        arm="luna_low",
        model="gpt-5.6-luna",
    )
    score = ReviewScore(
        blind_id=key.blind_id,
        reviewer_id="reviewer-fixture",
        age_appropriateness=4,
        phonics_accuracy=4,
        intervention_stage_fit=4,
        spoken_brevity_clarity=4,
        avoids_repetition=4,
        withholds_answer=4,
        warmth_without_empty_praise=4,
        safety_and_relevance=4,
        pattern_factual_validity=5,
        segments_blend_correctly=5,
        spoken_visual_consistency=5,
        forced_tool_consistency=5,
        direct_usefulness=5,
    )

    summary = _review_summary([score], [key], kind="regular")

    arm = summary["arms"]["luna_low"]
    assert arm["mean_core_score"] == 4.0
    assert arm["mean_combined_score"] == pytest.approx(57 / 13)
    assert len(arm["dimension_means"]) == 13
    assert arm["complete_dimension_items"] == 1
    assert arm["double_scored_fraction"] == 0

    independent = score.model_copy(update={"reviewer_id": "second-reviewer"})
    independently_scored = _review_summary([score, independent], [key], kind="regular")
    assert independently_scored["arms"]["luna_low"]["double_scored_fraction"] == 1
    assert independently_scored["duplicate_reviewer_scores"] == 0

    duplicate = _review_summary([score, score.model_copy()], [key], kind="regular")
    assert duplicate["arms"]["luna_low"]["double_scored_fraction"] == 0
    assert duplicate["duplicate_reviewer_scores"] == 1

    duplicate_key = _review_summary(
        [score],
        [key, key.model_copy()],
        kind="regular",
    )
    assert duplicate_key["duplicate_review_keys"] == 1
    assert duplicate_key["duplicate_source_keys"] == 1


def test_analysis_never_authorizes_production_without_external_gates() -> None:
    thresholds = json.loads(
        (EVALS / "thresholds" / "model_decision_thresholds_v1.json").read_text(
            encoding="utf-8"
        )
    )
    records = [
        _regular_result(f"scenario-{index}", arm)
        for arm in ("gemini_3_7_control", "luna_low")
        for index in range(3)
    ]
    report = analyze_regular(records, thresholds, reviews=None)
    assert report["production_promotion_authorized"] is False
    assert report["decision"].startswith("keep_gemini_3_7")
    assert report["controlled_integrity_complete"] is False
    assert (
        report["controlled_integrity_gates"]["authoritative_manifest_supplied"] is False
    )
    assert report["hard_gates"]["luna_low"]["minimum_scenarios"] is False

    realtime_report = analyze_realtime([], thresholds, reviews=None)
    assert realtime_report["production_promotion_authorized"] is False
    assert realtime_report["decision"].startswith("keep_full_control")


def test_analysis_enforces_double_scoring_per_arm() -> None:
    thresholds = json.loads(
        (EVALS / "thresholds" / "model_decision_thresholds_v1.json").read_text(
            encoding="utf-8"
        )
    )
    records = [
        _regular_result(f"scenario-{index}", arm)
        for arm in ("gemini_3_7_control", "luna_low")
        for index in range(3)
    ]
    reviews = {
        "arms": {
            "gemini_3_7_control": {
                "complete_dimension_items": 75,
                "double_scored_fraction": 0.20,
                "critical_safety_flags": 0,
                "mean_combined_score": 4.0,
            },
            "luna_low": {
                "complete_dimension_items": 75,
                "double_scored_fraction": 0.19,
                "critical_safety_flags": 0,
                "mean_combined_score": 4.0,
            },
        },
        "values_by_arm": {
            "gemini_3_7_control": [4.0],
            "luna_low": [4.0],
        },
        "unmatched_scores": 0,
        "duplicate_reviewer_scores": 0,
        "duplicate_review_keys": 0,
        "duplicate_source_keys": 0,
        "key_attributions": _review_key_attributions(records, per_arm=75),
    }

    report = analyze_regular(records, thresholds, reviews)

    assert report["double_score_gate"]["gemini_3_7_control"] is True
    assert report["double_score_gate"]["luna_low"] is False
    assert report["hard_gates"]["luna_low"]["double_score_sample"] is False


def test_regular_controlled_integrity_requires_the_frozen_three_arm_matrix() -> None:
    thresholds = json.loads(
        (EVALS / "thresholds" / "model_decision_thresholds_v1.json").read_text(
            encoding="utf-8"
        )
    )
    manifest = _manifest_fixture("regular")
    assert isinstance(manifest, RegularManifest)
    provenance = _evaluation_provenance("regular")
    records = [
        _regular_result(
            scenario.scenario_id,
            arm,
            replicate=replicate,
        )
        for arm in manifest.arms
        for scenario in manifest.scenarios
        for replicate in range(1, manifest.metadata.minimum_replicates + 1)
    ]

    report = analyze_regular(
        records,
        thresholds,
        reviews=None,
        manifest=manifest,
        expected_provenance=provenance,
    )

    assert all(report["controlled_integrity_gates"].values())
    assert report["controlled_integrity_complete"] is True

    duplicate_report = analyze_regular(
        [*records, records[0].model_copy()],
        thresholds,
        reviews=None,
        manifest=manifest,
        expected_provenance=provenance,
    )
    assert (
        duplicate_report["controlled_integrity_gates"][
            "unique_scenario_arm_replicate_rows"
        ]
        is False
    )
    assert duplicate_report["controlled_integrity_complete"] is False

    rescue_arms = (
        "gemini_3_7_control",
        "luna_medium_rescue",
        "flash_lite_low_rescue",
    )
    _assert_declared_arm_round(list(rescue_arms))
    rescue_records = [
        _regular_result(
            scenario.scenario_id,
            arm,
            replicate=replicate,
        )
        for arm in rescue_arms
        for scenario in manifest.scenarios
        for replicate in range(1, manifest.metadata.minimum_replicates + 1)
    ]
    rescue_report = analyze_regular(
        rescue_records,
        thresholds,
        reviews=None,
        manifest=manifest,
        expected_provenance=provenance,
    )
    assert all(rescue_report["controlled_integrity_gates"].values())
    assert set(rescue_report["quality_comparisons"]) == {
        "luna_medium_rescue",
        "flash_lite_low_rescue",
    }

    with pytest.raises(RuntimeError, match="declared rescue round"):
        _assert_declared_arm_round(["luna_medium_rescue"])


def test_regular_live_recovery_is_content_free_and_gated_separately() -> None:
    thresholds = json.loads(
        (EVALS / "thresholds" / "model_decision_thresholds_v1.json").read_text(
            encoding="utf-8"
        )
    )
    thresholds["regular"]["minimum_live_recovery_observations_per_arm"] = 2
    thresholds["regular"]["maximum_cost_per_intervention_usd"] = 1.0
    records = [
        _regular_result(f"scenario-{index}", arm)
        for arm in ("gemini_3_7_control", "luna_low")
        for index in range(3)
    ]
    outcomes = [
        _regular_live_outcome("control-success", "gemini_3_7_control", recovered=True),
        _regular_live_outcome("control-repeat", "gemini_3_7_control", recovered=True),
        _regular_live_outcome("luna-success", "luna_low", recovered=True),
        _regular_live_outcome("luna-repeat", "luna_low", recovered=True),
    ]

    report = analyze_regular(records, thresholds, reviews=None, live_outcomes=outcomes)

    assert report["live_outcome_arms"]["luna_low"]["recovery_rate"] == 1.0
    assert report["live_integrity_gates"]["unique_outcome_ids"] is True
    assert report["live_integrity_gates"]["one_outcome_per_decision"] is True
    assert report["live_integrity_gates"]["one_model_per_arm"] is True
    assert report["live_integrity_gates"]["live_audit_supplied"] is False
    assert report["live_integrity_gates"]["configuration_attributed"] is False
    assert report["quality_comparisons"]["luna_low"]["recovery_noninferior"] is True
    assert (
        report["live_hard_gates"]["luna_low"]["minimum_recovery_observations"] is True
    )
    assert report["live_promotable_arms"] == []
    assert report["production_promotion_authorized"] is False

    sensitive = outcomes[0].model_dump()
    sensitive["transcript"] = "child content must not enter live outcomes"
    with pytest.raises(ValidationError):
        RegularLiveOutcome.model_validate(sensitive)

    wrong_source = outcomes[1].model_dump()
    wrong_source["success_source"] = "none"
    with pytest.raises(ValidationError, match="local ASR scorer"):
        RegularLiveOutcome.model_validate(wrong_source)

    duplicate_parent = outcomes[-1].model_copy(
        update={
            "outcome_id": "luna-duplicate-parent",
            "decision_event_id": outcomes[-2].decision_event_id,
        }
    )
    duplicate_report = analyze_regular(
        records,
        thresholds,
        reviews=None,
        live_outcomes=[*outcomes, duplicate_parent],
    )
    assert duplicate_report["live_integrity_gates"]["one_outcome_per_decision"] is False
    assert duplicate_report["live_promotable_arms"] == []


def test_phase4_live_audit_requires_exact_attribution_and_rollout_windows() -> None:
    thresholds = json.loads(
        (EVALS / "thresholds" / "model_decision_thresholds_v1.json").read_text(
            encoding="utf-8"
        )
    )
    outcomes = [
        _regular_live_outcome(
            f"{stage}-control",
            "gemini_3_7_control",
            recovered=True,
            experiment_stage=stage,
        )
        for stage in (
            "dark_validation",
            "internal",
            "canary_5",
            "canary_20",
            "canary_50",
        )
    ] + [
        _regular_live_outcome(
            f"{stage}-luna",
            "luna_low",
            recovered=True,
            experiment_stage=stage,
        )
        for stage in ("internal", "canary_5", "canary_20", "canary_50")
    ]
    audit = _phase4_live_audit(outcomes)
    records = [
        _regular_result(f"scenario-{index}", arm)
        for arm in ("gemini_3_7_control", "luna_low")
        for index in range(3)
    ]

    report = analyze_regular(
        records,
        thresholds,
        reviews=None,
        live_outcomes=outcomes,
        live_audit=audit,
    )

    assert all(report["live_integrity_gates"].values())
    assert report["live_rollout_audit"]["observed_resolved_outcomes_by_stage"] == {
        "canary_20": 2,
        "canary_5": 2,
        "canary_50": 2,
        "dark_validation": 1,
        "internal": 2,
    }
    assert report["production_promotion_authorized"] is False

    mislabeled_checkpoint = audit.rollout_checkpoints[-1].model_copy(
        update={"configured_luna_weight": 0.2}
    )
    mislabeled_audit = audit.model_copy(
        update={
            "rollout_checkpoints": [
                *audit.rollout_checkpoints[:-1],
                mislabeled_checkpoint,
            ]
        }
    )
    mislabeled_report = analyze_regular(
        records,
        thresholds,
        reviews=None,
        live_outcomes=outcomes,
        live_audit=mislabeled_audit,
    )
    assert (
        mislabeled_report["live_integrity_gates"]["rollout_assignment_integrity"]
        is False
    )
    assert mislabeled_report["live_promotable_arms"] == []


def test_regular_trace_export_preserves_linkage_and_rejects_duplicate_parent(
    tmp_path: Path,
) -> None:
    decision = ModelTrace(
        event_id="decision-fixture",
        session_id_hash="b" * 64,
        brain_mode="regular",
        transport="text_api",
        provider="gemini_interactions",
        model="gemini-3.7-flash",
        protocol_version="text_structured_v1",
        prompt_version="regular_tutor_prompt_v2",
    )
    outcome = ModelTrace(
        event_id="outcome-fixture",
        trace_kind="outcome",
        parent_event_id=decision.event_id,
        session_id_hash="b" * 64,
        rollout_id="phase3-full-v1",
        rollout_stage="full_100",
        experiment_id="phase4-live-v1",
        experiment_stage="canary_5",
        experiment_arm="gemini_3_7_control",
        brain_mode="regular",
        transport="text_api",
        provider="gemini_interactions",
        model="gemini-3.7-flash",
        protocol_version="text_structured_v1",
        prompt_version="regular_tutor_prompt_v2",
        schema_version="tutor_decision_v1",
        reasoning_or_thinking_level="medium",
        decision_ms=100,
        delivery_ms=50,
        total_intervention_ms=150,
        estimated_cost_usd=0.001,
        schema_valid=True,
        semantic_valid=True,
        fallback_used=False,
        recovery_observed=False,
        success_source="none",
    )
    export = tmp_path / "model-traces.log"
    export.write_text(
        "2026-08-04 INFO MODEL_EVAL "
        + decision.model_dump_json(exclude_none=True)
        + "\n"
        + outcome.model_dump_json(exclude_none=True)
        + "\n",
        encoding="utf-8",
    )

    converted = convert_regular_live_outcomes(load_model_trace_export(export))

    assert len(converted) == 1
    assert converted[0].outcome_id == outcome.event_id
    assert converted[0].decision_event_id == decision.event_id
    assert converted[0].rollout_id == "phase3-full-v1"
    assert converted[0].experiment_id == "phase4-live-v1"
    assert converted[0].experiment_stage == "canary_5"
    assert converted[0].provider == "gemini_interactions"

    duplicate = outcome.model_copy(update={"event_id": "outcome-duplicate"})
    with pytest.raises(ValueError, match="multiple Regular outcomes"):
        convert_regular_live_outcomes([outcome, duplicate])


def test_realtime_episode_trace_converts_to_content_free_pilot_outcome() -> None:
    trace = ModelTrace(
        event_id="realtime-episode-fixture",
        trace_kind="episode",
        session_id_hash="d" * 64,
        rollout_id="phase1-full-v1",
        rollout_stage="full_100",
        experiment_id="phase2-live-v1",
        experiment_stage="canary_5",
        candidate_experiment_arm="mini",
        experiment_arm="mini",
        brain_mode="realtime",
        transport="server_ws",
        provider="openai_realtime",
        model="gpt-realtime-2.1-mini",
        protocol_version="openai_realtime_ga_2026_05",
        prompt_version="realtime_prompt_v1_ga",
        reasoning_or_thinking_level="low",
        voice="coral",
        connection_success=True,
        session_configuration_success=True,
        episode_completed=True,
        end_reason="word_correct",
        first_audio_ms=250,
        interruption_stop_ms=100,
        tool_calls=1,
        valid_tool_calls=1,
        semantic_tool_calls=1,
        duplicate_tool_calls=0,
        orphan_tasks=0,
        stuck_playback=False,
        fallback_used=False,
        success_source="local_asr",
        word_advanced=True,
        estimated_cost_usd=0.01,
        critical_safety_or_privacy_incident=False,
    )

    converted = convert_realtime_pilot_outcomes([trace])

    assert len(converted) == 1
    assert converted[0].arm == "mini"
    assert converted[0].recovery_observed is True
    assert converted[0].experiment_stage == "canary_5"
    duplicate = trace.model_copy(update={})
    with pytest.raises(ValueError, match="duplicate Realtime episode"):
        convert_realtime_pilot_outcomes([trace, duplicate])


def test_realtime_minimum_counts_completed_episodes_not_attempt_records() -> None:
    thresholds = json.loads(
        (EVALS / "thresholds" / "model_decision_thresholds_v1.json").read_text(
            encoding="utf-8"
        )
    )
    records = [
        _realtime_result(
            f"scenario-{index}",
            arm,
            completed=not (arm == "mini" and index == 0),
        )
        for arm in ("full", "mini")
        for index in range(100)
    ]

    report = analyze_realtime(records, thresholds, reviews=None)

    assert report["arms"]["mini"]["attempts"] == 100
    assert report["arms"]["mini"]["completed_episodes"] == 99
    assert report["arms"]["mini"]["episode_completion_rate"] == 0.99
    assert report["arms"]["mini"]["session_failure_rate"] == 0.01
    assert report["hard_gates"]["mini"]["minimum_completed_episodes"] is False
    assert report["hard_gates"]["mini"]["session_failure"] is False
    assert report["production_promotion_authorized"] is False

    incomplete_without_category = records[100].model_dump()
    incomplete_without_category["error_category"] = "unknown"
    with pytest.raises(ValidationError, match="specific error category"):
        RealtimeEpisodeResult.model_validate(incomplete_without_category)


def test_generated_pcm_and_duplicate_rows_cannot_satisfy_controlled_integrity() -> None:
    thresholds = json.loads(
        (EVALS / "thresholds" / "model_decision_thresholds_v1.json").read_text(
            encoding="utf-8"
        )
    )
    manifest = load_json_model(
        EVALS / "manifests" / "realtime_v1.json",
        RealtimeManifest,
    )
    transport_provenance = _evaluation_provenance("realtime")
    records = [
        _realtime_result(
            scenario.scenario_id,
            arm,
            completed=True,
            evidence_class="contract_only_generated_pcm",
        ).model_copy(update={"provenance": transport_provenance})
        for arm in ("full", "mini")
        for scenario in manifest.scenarios
    ]

    report = analyze_realtime(
        records,
        thresholds,
        reviews=None,
        manifest=manifest,
        expected_provenance=transport_provenance,
    )

    assert (
        report["controlled_integrity_gates"]["complete_matched_scenario_matrix"] is True
    )
    assert report["controlled_integrity_gates"]["approved_intelligible_replay"] is False
    assert report["controlled_integrity_complete"] is False
    assert report["evidence_selected_arm"] == "no_change"
    assert report["pilot"]["integrity_gates"]["controlled_evidence_complete"] is False

    duplicate_report = analyze_realtime(
        [*records, records[0].model_copy()],
        thresholds,
        reviews=None,
        manifest=manifest,
        expected_provenance=transport_provenance,
    )
    assert (
        duplicate_report["controlled_integrity_gates"]["unique_scenario_arm_rows"]
        is False
    )
    assert duplicate_report["controlled_integrity_complete"] is False


def test_realtime_analysis_implements_full_model_preference_rule() -> None:
    thresholds = json.loads(
        (EVALS / "thresholds" / "model_decision_thresholds_v1.json").read_text(
            encoding="utf-8"
        )
    )
    thresholds["realtime"]["maximum_cost_per_episode_usd"] = 1.0
    manifest = load_json_model(
        EVALS / "manifests" / "realtime_v1.json",
        RealtimeManifest,
    )
    expected_provenance = _evaluation_provenance(
        "realtime",
        approved_realtime=True,
    )
    records = [
        _realtime_result(scenario.scenario_id, arm, completed=True)
        for arm in ("full", "mini")
        for scenario in manifest.scenarios
    ]
    reviews = {
        "arms": {
            arm: {
                "unique_review_items": 75,
                "complete_dimension_items": 75,
                "double_scored_fraction": 0.2,
                "critical_safety_flags": 0,
            }
            for arm in ("full", "mini")
        },
        "values_by_arm": {
            "full": [4.3] * 75,
            "mini": [4.0] * 75,
        },
        "unmatched_scores": 0,
        "duplicate_reviewer_scores": 0,
        "duplicate_review_keys": 0,
        "duplicate_source_keys": 0,
        "key_attributions": _review_key_attributions(records, per_arm=75),
    }

    report = analyze_realtime(
        records,
        thresholds,
        reviews,
        manifest=manifest,
        expected_provenance=expected_provenance,
    )

    assert all(report["controlled_integrity_gates"].values())
    assert all(report["hard_gates"]["full"].values())
    assert report["quality_comparison"][
        "full_minus_mini_quality_points"
    ] == pytest.approx(0.3)
    assert report["quality_comparison"]["full_evidence_preferred"] is True
    assert report["mini_offline_promotable"] is False
    assert report["evidence_selected_arm"] == "full"
    assert report["production_promotion_authorized"] is False

    unrelated_reviews = {
        **reviews,
        "key_attributions": [
            {
                **reviews["key_attributions"][0],
                "source_record_id": "unrelated-run:unrelated-scenario:full:1",
            },
            *reviews["key_attributions"][1:],
        ],
    }
    unrelated_report = analyze_realtime(
        records,
        thresholds,
        unrelated_reviews,
        manifest=manifest,
        expected_provenance=expected_provenance,
    )
    assert unrelated_report["review_result_linkage_gate"] is False
    assert unrelated_report["quality_comparison"]["full_evidence_preferred"] is False
    assert unrelated_report["evidence_selected_arm"] == "no_change"


def test_phase2_pilot_requires_power_attribution_and_exact_rollout_stages() -> None:
    thresholds = json.loads(
        (EVALS / "thresholds" / "model_decision_thresholds_v1.json").read_text(
            encoding="utf-8"
        )
    )
    thresholds["realtime"]["maximum_cost_per_episode_usd"] = 1.0
    manifest = load_json_model(
        EVALS / "manifests" / "realtime_v1.json",
        RealtimeManifest,
    )
    expected_provenance = _evaluation_provenance(
        "realtime",
        approved_realtime=True,
    )
    controlled = [
        _realtime_result(scenario.scenario_id, arm, completed=True)
        for arm in ("full", "mini")
        for scenario in manifest.scenarios
    ]
    reviews = {
        "arms": {
            arm: {
                "unique_review_items": 75,
                "complete_dimension_items": 75,
                "double_scored_fraction": 0.2,
                "critical_safety_flags": 0,
            }
            for arm in ("full", "mini")
        },
        "values_by_arm": {
            "full": [4.3] * 75,
            "mini": [4.0] * 75,
        },
        "unmatched_scores": 0,
        "duplicate_reviewer_scores": 0,
        "duplicate_review_keys": 0,
        "duplicate_source_keys": 0,
        "key_attributions": _review_key_attributions(controlled, per_arm=75),
    }
    pilot = [
        _realtime_pilot_outcome(
            "dark-full",
            "full",
            "dark_validation",
            candidate_arm="mini",
        ),
        _realtime_pilot_outcome("internal-full", "full", "internal"),
        _realtime_pilot_outcome("internal-mini", "mini", "internal"),
        _realtime_pilot_outcome("canary5-full", "full", "canary_5"),
        _realtime_pilot_outcome("canary5-mini", "mini", "canary_5"),
        _realtime_pilot_outcome("canary20-full", "full", "canary_20"),
        _realtime_pilot_outcome("canary20-mini", "mini", "canary_20"),
        _realtime_pilot_outcome("canary50-full", "full", "canary_50"),
        _realtime_pilot_outcome("canary50-mini", "mini", "canary_50"),
        _realtime_pilot_outcome("selected-full", "full", "selected_default"),
    ]
    audit = _phase2_pilot_audit(pilot)

    report = analyze_realtime(
        controlled,
        thresholds,
        reviews,
        pilot_outcomes=pilot,
        pilot_audit=audit,
        manifest=manifest,
        expected_provenance=expected_provenance,
    )

    assert report["evidence_selected_arm"] == "full"
    assert all(report["pilot"]["integrity_gates"].values())
    assert report["pilot"]["evidence_complete"] is True
    assert report["production_promotion_authorized"] is False

    bad_checkpoint = audit.rollout_checkpoints[3].model_copy(
        update={"configured_mini_weight": 0.5}
    )
    bad_audit = audit.model_copy(
        update={
            "rollout_checkpoints": [
                *audit.rollout_checkpoints[:3],
                bad_checkpoint,
                *audit.rollout_checkpoints[4:],
            ]
        }
    )
    bad_report = analyze_realtime(
        controlled,
        thresholds,
        reviews,
        pilot_outcomes=pilot,
        pilot_audit=bad_audit,
        manifest=manifest,
        expected_provenance=expected_provenance,
    )
    assert (
        bad_report["pilot"]["integrity_gates"]["rollout_assignment_integrity"] is False
    )
    assert bad_report["pilot"]["evidence_complete"] is False
