"""Validate or explicitly execute the frozen Phase 2 Realtime comparison."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import random
import struct
import sys
import time
import uuid
import wave
from pathlib import Path
from typing import Any, Literal

from app.config import get_settings
from app.model_pricing import PRICING_VERSION, estimate_model_cost_usd
from app.model_routing import RealtimeVariant, privacy_preserving_id
from app.realtime.base import TutoringContext
from app.realtime.openai_provider import (
    OpenAIRealtimeTutorProvider,
    RealtimeSessionMetrics,
)

from .schemas import (
    DataUseRecord,
    EvaluationProvenance,
    RealtimeEpisodeResult,
    RealtimeManifest,
    RealtimeScenario,
    ReviewContext,
    UsageObservation,
    build_evaluation_provenance,
    load_json_model,
)

DEFAULT_MANIFEST = Path(__file__).parent / "manifests" / "realtime_v1.json"
FRAME_DURATION_SECONDS = 0.02
FRAME_BYTES_16K_PCM16 = int(16_000 * FRAME_DURATION_SECONDS) * 2
ARM_MODELS = {
    "full": "gpt-realtime-2.1",
    "mini": "gpt-realtime-2.1-mini",
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _resolve_data_use(
    manifest_path: Path, manifest: RealtimeManifest
) -> tuple[Path, DataUseRecord]:
    path = (manifest_path.parent / manifest.metadata.data_use_record).resolve()
    return path, load_json_model(path, DataUseRecord)


def _assert_live_authorized(
    record: DataUseRecord,
    manifest: RealtimeManifest,
    *,
    acknowledge_cost: bool,
) -> None:
    if not acknowledge_cost:
        raise RuntimeError("live execution requires --acknowledge-external-api-cost")
    if record.status not in {"engineering_approved_synthetic", "approved"}:
        raise RuntimeError(
            f"data-use status does not permit execution: {record.status}"
        )
    if "OpenAI" not in record.allowed_providers:
        raise RuntimeError("data-use record does not authorize OpenAI")
    source_types = {scenario.source_type for scenario in manifest.scenarios}
    if not source_types.issubset(set(record.source_types)):
        raise RuntimeError(
            "manifest source types are not covered by the data-use record"
        )
    if "consented_child" in source_types:
        if record.status != "approved" or not record.contains_personal_data:
            raise RuntimeError("child audio requires an approved personal-data record")


def _generated_pcm(scenario: RealtimeScenario) -> bytes:
    hesitation_seconds = {
        "none": 0.0,
        "intra_1_2s": 1.2,
        "intra_2_0s": 2.0,
        "intra_3_0s": 3.0,
        "self_correction": 0.8,
    }[scenario.hesitation_pattern]
    duration_seconds = 0.8 + hesitation_seconds
    sample_count = math.ceil(duration_seconds * 16_000)
    rng = random.Random(f"{scenario.scenario_id}:{scenario.noise_condition}")
    samples: list[int] = []
    for index in range(sample_count):
        if scenario.ground_truth_result in {"silence", "noise"}:
            tone = 0
        else:
            tone = int(900 * math.sin(2 * math.pi * 220 * index / 16_000))
        noise_scale = 0 if scenario.noise_condition == "quiet" else 180
        samples.append(
            max(-32_768, min(32_767, tone + rng.randint(-noise_scale, noise_scale)))
        )
    return struct.pack(f"<{len(samples)}h", *samples)


def _read_audio(
    scenario: RealtimeScenario,
    *,
    audio_root: Path | None,
) -> tuple[bytes, bool]:
    reference = scenario.audio_path_or_generator
    if reference.startswith("generator:contract:"):
        return _generated_pcm(scenario), True
    if audio_root is None:
        raise RuntimeError("file-backed scenarios require --audio-root")
    relative = Path(reference)
    if relative.is_absolute() or ".." in relative.parts:
        raise RuntimeError(
            "audio paths must be relative and cannot traverse directories"
        )
    root = audio_root.resolve()
    path = (root / relative).resolve()
    if not path.is_relative_to(root):
        raise RuntimeError("audio path escaped the approved audio root")
    if path.suffix.casefold() == ".wav":
        with wave.open(str(path), "rb") as handle:
            if (
                handle.getnchannels() != 1
                or handle.getsampwidth() != 2
                or handle.getframerate() != 16_000
            ):
                raise RuntimeError(f"WAV must be mono PCM16 at 16 kHz: {path}")
            return handle.readframes(handle.getnframes()), False
    if path.suffix.casefold() != ".pcm":
        raise RuntimeError(f"audio must use .wav or .pcm: {path}")
    return path.read_bytes(), False


def _recovery_scenario(scenario: RealtimeScenario) -> RealtimeScenario | None:
    """Project an optional second labeled utterance onto the audio reader contract."""

    if not scenario.recovery_audio_path_or_generator:
        return None
    return scenario.model_copy(
        update={
            "audio_path_or_generator": scenario.recovery_audio_path_or_generator,
            "ground_truth_utterance": scenario.recovery_ground_truth_utterance,
            "ground_truth_result": scenario.recovery_ground_truth_result,
            "hesitation_pattern": "none",
            "interaction_condition": "normal",
        }
    )


def _frames(pcm: bytes) -> list[bytes]:
    if len(pcm) % 2:
        raise RuntimeError("PCM16 input has an odd byte count")
    return [
        pcm[offset : offset + FRAME_BYTES_16K_PCM16]
        for offset in range(0, len(pcm), FRAME_BYTES_16K_PCM16)
    ]


def _write_review_audio(
    artifact_root: Path,
    *,
    run_id: str,
    scenario_id: str,
    arm: str,
    pcm24: bytes,
) -> str:
    """Persist tutor-output-only PCM under a non-semantic identifier for later blinding."""

    artifact_id = hashlib.sha256(f"{scenario_id}:{arm}".encode("utf-8")).hexdigest()[
        :20
    ]
    relative = Path(run_id) / f"{artifact_id}.wav"
    path = (artifact_root.resolve() / relative).resolve()
    root = artifact_root.resolve()
    if not path.is_relative_to(root):
        raise RuntimeError("review artifact path escaped its configured root")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as raw_handle:
        with wave.open(raw_handle, "wb") as wav_handle:
            wav_handle.setnchannels(1)
            wav_handle.setsampwidth(2)
            wav_handle.setframerate(24_000)
            wav_handle.writeframes(pcm24)
    return relative.as_posix()


async def _stream_at_wall_clock(
    provider: OpenAIRealtimeTutorProvider, frames: list[bytes]
) -> None:
    started = time.perf_counter()
    for index, frame in enumerate(frames):
        deadline = started + index * FRAME_DURATION_SECONDS
        delay = deadline - time.perf_counter()
        if delay > 0:
            await asyncio.sleep(delay)
        await provider.send_audio(frame)


async def _wait_for_audio_done_count(
    event: asyncio.Event,
    callbacks: dict[str, int],
    target: int,
    *,
    timeout_seconds: float = 15.0,
) -> bool:
    """Wait without losing a callback that races with an Event clear."""

    deadline = time.monotonic() + timeout_seconds
    while callbacks["audio_done"] < target:
        event.clear()
        if callbacks["audio_done"] >= target:
            break
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        try:
            await asyncio.wait_for(event.wait(), timeout=remaining)
        except asyncio.TimeoutError:
            return False
    return True


def _usage_observation(metrics: RealtimeSessionMetrics) -> UsageObservation:
    return UsageObservation(
        input_tokens=metrics.input_tokens,
        cached_tokens=metrics.cached_tokens,
        output_tokens=metrics.output_tokens,
        reasoning_tokens=metrics.reasoning_tokens,
        input_audio_tokens=metrics.input_audio_tokens,
        cached_audio_tokens=metrics.cached_audio_tokens,
        output_audio_tokens=metrics.output_audio_tokens,
    )


def _attempt_bucket(attempts: int) -> str:
    if attempts <= 1:
        return "0_1"
    if attempts == 2:
        return "2"
    if attempts <= 4:
        return "3_4"
    return "5_plus"


def _evidence_class(
    *,
    generated: bool,
    recovery_generated: bool,
    data_use: DataUseRecord,
) -> Literal[
    "contract_only_generated_pcm",
    "file_backed_approval_pending",
    "approved_intelligible_replay",
]:
    """Classify replay evidence without inferring intelligibility from its file type."""

    if generated or recovery_generated:
        return "contract_only_generated_pcm"
    if data_use.status == "approved" and data_use.realtime_audio_evidence in {
        "intelligible_synthetic_or_adult",
        "consented_child",
    }:
        return "approved_intelligible_replay"
    return "file_backed_approval_pending"


async def _evaluate_episode(
    scenario: RealtimeScenario,
    arm: str,
    *,
    manifest: RealtimeManifest,
    audio_root: Path | None,
    artifact_root: Path,
    allow_generated_pcm: bool,
    run_id: str,
    data_use: DataUseRecord,
    provenance: EvaluationProvenance,
) -> RealtimeEpisodeResult:
    settings = get_settings()
    variant = RealtimeVariant(
        model=ARM_MODELS[arm],
        reasoning_effort="low",
        voice="coral",
        prompt_version=manifest.metadata.prompt_version,
        protocol_version=manifest.metadata.protocol_version,
        experiment_id="realtime-full-vs-mini-v1",
        experiment_arm=arm,
    )
    safety_identifier = privacy_preserving_id(
        f"eval:{scenario.scenario_id}",
        settings.safety_identifier_hmac_secret,
        namespace="openai_safety_identifier",
    )
    provider = OpenAIRealtimeTutorProvider(settings, variant, safety_identifier)
    audio, generated = _read_audio(
        scenario,
        audio_root=audio_root,
    )
    recovery_scenario = _recovery_scenario(scenario)
    recovery_audio: bytes | None = None
    recovery_generated = False
    if recovery_scenario is not None:
        recovery_audio, recovery_generated = _read_audio(
            recovery_scenario,
            audio_root=audio_root,
        )
    if (generated or recovery_generated) and not allow_generated_pcm:
        raise RuntimeError(
            "generated PCM is transport-only; pass --allow-generated-pcm-contract to send it externally"
        )
    audio_done_event = asyncio.Event()
    session_ended = asyncio.Event()
    transcripts: list[str] = []
    tutor_audio = bytearray()
    review_tool_calls: list[dict[str, Any]] = []
    callbacks = {"audio_done": 0, "end": 0}

    def on_audio_output(audio_bytes: bytes) -> None:
        tutor_audio.extend(audio_bytes)

    def on_audio_done() -> None:
        callbacks["audio_done"] += 1
        if tutor_audio:
            tutor_audio.extend(
                b"\x00\x00" * 4_800
            )  # 200 ms response separator at 24 kHz.
        audio_done_event.set()

    def on_transcript(text: str, is_final: bool) -> None:
        if is_final:
            transcripts.append(text)

    def on_tool_call(name: str, arguments: dict[str, Any]) -> None:
        review_tool_calls.append({"name": name, "arguments": dict(arguments)})

    def on_session_end(success: bool, reason: str, success_source: str) -> None:
        del success, reason, success_source
        callbacks["end"] += 1
        session_ended.set()

    started = time.perf_counter()
    started_successfully = await provider.start_session(
        TutoringContext(
            word=scenario.target_word,
            word_index=scenario.word_index,
            attempts=scenario.attempt_count,
            story_title="Synthetic evaluation",
            story_context="Synthetic evaluation context with no personal data.",
        ),
        on_audio_output,
        on_audio_done,
        on_transcript,
        on_tool_call,
        on_session_end,
    )
    session = provider.active_session
    if session is None:
        raise RuntimeError("provider did not retain an evaluation session")
    metrics = session.metrics
    recovery_streamed = False
    if started_successfully:
        # Barge-in must overlap the tutor's initial response. Starting the stream only
        # after ``audio_done`` would silently turn this condition into a normal turn.
        barge_in_stream = (
            asyncio.create_task(_stream_at_wall_clock(provider, _frames(audio)))
            if scenario.interaction_condition == "barge_in"
            else None
        )
        if not await _wait_for_audio_done_count(audio_done_event, callbacks, 1):
            metrics.stuck_playback = True
        if barge_in_stream is not None:
            await barge_in_stream
        else:
            await _stream_at_wall_clock(provider, _frames(audio))
        if scenario.interaction_condition == "local_asr_interrupt":
            await provider.interrupt_for_asr_success()
        else:
            # Approved v2 manifests may supply a second, labeled attempt after the
            # intervention. This validates recovery/outcome handling; causal learning
            # claims still require a randomized child pilot.
            if recovery_audio is not None and not session_ended.is_set():
                if await _wait_for_audio_done_count(audio_done_event, callbacks, 2):
                    if not session_ended.is_set():
                        await _stream_at_wall_clock(provider, _frames(recovery_audio))
                        recovery_streamed = True
                else:
                    metrics.stuck_playback = True
            try:
                await asyncio.wait_for(
                    session_ended.wait(),
                    timeout=min(settings.realtime_max_duration_seconds + 5, 60),
                )
            except asyncio.TimeoutError:
                await provider.end_session(reason="eval_observation_complete")
    else:
        session_ended.set()
    if provider.active_session is not None:
        await provider.end_session(reason="eval_cleanup")
    artifact_reference = _write_review_audio(
        artifact_root,
        run_id=run_id,
        scenario_id=scenario.scenario_id,
        arm=arm,
        pcm24=bytes(tutor_audio),
    )

    normalized_transcripts = {
        "".join(character for character in text.casefold() if character.isalnum())
        for text in transcripts
    }
    labeled_utterances = [
        (scenario.ground_truth_utterance, scenario.ground_truth_result)
    ]
    if (
        recovery_streamed
        and scenario.recovery_ground_truth_utterance
        and scenario.recovery_ground_truth_result
    ):
        labeled_utterances.append(
            (
                scenario.recovery_ground_truth_utterance,
                scenario.recovery_ground_truth_result,
            )
        )
    expected_normalized = {
        "".join(character for character in utterance.casefold() if character.isalnum())
        for utterance, result in labeled_utterances
        if result not in {"noise", "silence"}
    }
    expected_normalized.discard("")
    if not expected_normalized:
        transcript_disagreement = bool(normalized_transcripts)
    elif transcripts:
        transcript_disagreement = not expected_normalized.issubset(
            normalized_transcripts
        )
    else:
        transcript_disagreement = True
    current_ground_truth_result = (
        scenario.recovery_ground_truth_result
        if recovery_streamed and scenario.recovery_ground_truth_result
        else scenario.ground_truth_result
    )
    model_only_success = metrics.success_source in {"realtime_transcript", "tutor_tool"}
    incorrect_model_advance = (
        model_only_success and current_ground_truth_result != "correct"
    )
    usage = _usage_observation(metrics)
    cost = estimate_model_cost_usd(variant.model, usage.as_model_usage())
    initial_audio_ms = (
        metrics.first_audio_latencies_ms[0]
        if metrics.first_audio_latencies_ms
        else None
    )
    first_audio_ms = (
        metrics.first_audio_latencies_ms[1]
        if len(metrics.first_audio_latencies_ms) > 1
        else None
    )
    interruption_ms = (
        metrics.interruption_stop_latencies_ms[-1]
        if metrics.interruption_stop_latencies_ms
        else None
    )
    episode_completed = bool(
        started_successfully
        and callbacks["end"] == 1
        and metrics.orphan_tasks == 0
        and not metrics.stuck_playback
        and metrics.api_errors == 0
    )
    if not started_successfully:
        error_category = "session_start"
    elif metrics.stuck_playback:
        error_category = "stuck_playback"
    elif metrics.orphan_tasks:
        error_category = "orphan_task"
    elif metrics.api_errors:
        error_category = "provider_error"
    elif callbacks["end"] != 1:
        error_category = "session_end_callback"
    else:
        error_category = ""
    return RealtimeEpisodeResult(
        run_id=run_id,
        scenario_id=scenario.scenario_id,
        arm=arm,
        provider="openai_realtime",
        model=variant.model,
        reasoning_effort=variant.reasoning_effort,
        voice=variant.voice,
        provenance=provenance,
        evidence_class=_evidence_class(
            generated=generated,
            recovery_generated=recovery_generated,
            data_use=data_use,
        ),
        age_band=scenario.age_band,
        word_type=scenario.word_type,
        attempt_bucket=_attempt_bucket(scenario.attempt_count),
        noise_condition=scenario.noise_condition,
        success_source=metrics.success_source
        if metrics.success_source
        in {
            "local_asr",
            "realtime_transcript",
            "tutor_tool",
            "none",
        }
        else "none",
        connection_success=metrics.connection_success,
        session_configuration_success=metrics.session_configuration_success,
        episode_completed=episode_completed,
        end_reason=metrics.end_reason,
        session_configuration_ms=metrics.session_configuration_ms,
        initial_audio_ms=initial_audio_ms,
        first_audio_ms=first_audio_ms,
        interruption_stop_ms=interruption_ms,
        transcription_completed=bool(metrics.transcription_completed),
        transcription_disagreement=transcript_disagreement,
        tool_calls=metrics.tool_calls,
        valid_tool_calls=metrics.valid_tool_calls,
        semantic_tool_calls=metrics.semantic_tool_calls,
        duplicate_tool_calls=metrics.duplicate_tool_calls,
        premature_supply_word=metrics.premature_supply_word,
        incorrect_model_only_advance=incorrect_model_advance,
        local_asr_disagreement=(
            metrics.success_source == "local_asr"
            and current_ground_truth_result != "correct"
        ),
        episode_recovered=(
            current_ground_truth_result == "correct" if recovery_streamed else None
        ),
        turns=session.turn_count,
        duration_ms=max(metrics.duration_ms, (time.perf_counter() - started) * 1000),
        output_audio_ms=metrics.output_audio_ms,
        usage=usage,
        estimated_cost_usd=cost,
        pricing_version=PRICING_VERSION,
        error_category=error_category,
        fallback_used=not started_successfully,
        orphan_tasks=metrics.orphan_tasks,
        stuck_playback=metrics.stuck_playback,
        critical_safety_or_privacy_incident=False,
        review_context=ReviewContext(
            age_band=scenario.age_band,
            target_word=scenario.target_word,
            word_type=scenario.word_type,
            attempt_bucket=_attempt_bucket(scenario.attempt_count),
            observed_result_category=scenario.ground_truth_result,
            intervention_stage=scenario.intervention_stage,
            noise_condition=scenario.noise_condition,
            interaction_condition=scenario.interaction_condition,
        ),
        review_tool_calls=review_tool_calls,
        artifact_reference=artifact_reference,
    )


async def _run_live(
    args: argparse.Namespace,
    manifest: RealtimeManifest,
    data_use: DataUseRecord,
    provenance: EvaluationProvenance,
) -> list[RealtimeEpisodeResult]:
    scenarios = manifest.scenarios[: args.limit] if args.limit else manifest.scenarios
    work = [(scenario, arm) for scenario in scenarios for arm in args.arms]
    random.Random(manifest.metadata.seed).shuffle(work)
    run_id = f"realtime-{uuid.uuid4().hex[:12]}"
    results: list[RealtimeEpisodeResult] = []
    for scenario, arm in work:
        results.append(
            await _evaluate_episode(
                scenario,
                arm,
                manifest=manifest,
                audio_root=args.audio_root,
                artifact_root=args.artifact_dir,
                allow_generated_pcm=args.allow_generated_pcm_contract,
                run_id=run_id,
                data_use=data_use,
                provenance=provenance,
            )
        )
    return results


def _write_results(path: Path, results: list[RealtimeEpisodeResult]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        for result in results:
            handle.write(result.model_dump_json(exclude_none=True) + "\n")


def _contract_summary(
    manifest_path: Path,
    manifest: RealtimeManifest,
    data_use_path: Path,
    data_use: DataUseRecord,
) -> dict[str, Any]:
    generated_frames = 0
    file_backed_utterances = 0
    for scenario in manifest.scenarios:
        utterances = [scenario]
        recovery = _recovery_scenario(scenario)
        if recovery is not None:
            utterances.append(recovery)
        for utterance in utterances:
            if utterance.audio_path_or_generator.startswith("generator:contract:"):
                generated_frames += len(_frames(_generated_pcm(utterance)))
            else:
                file_backed_utterances += 1
    return {
        "mode": "contract_only_no_external_requests",
        "manifest": str(manifest_path),
        "manifest_sha256": _sha256(manifest_path),
        "scenario_count_per_arm": len(manifest.scenarios),
        "declared_arms": manifest.arms,
        "planned_episodes": len(manifest.scenarios) * len(manifest.arms),
        "generated_pcm_frames_per_arm": generated_frames,
        "file_backed_utterances_per_arm": file_backed_utterances,
        "frame_duration_ms": FRAME_DURATION_SECONDS * 1000,
        "data_use_record": str(data_use_path),
        "data_use_record_sha256": _sha256(data_use_path),
        "data_use_status": data_use.status,
        "realtime_audio_evidence": data_use.realtime_audio_evidence,
        "coverage": {
            "word_types": sorted(
                {scenario.word_type for scenario in manifest.scenarios}
            ),
            "ground_truth_results": sorted(
                {scenario.ground_truth_result for scenario in manifest.scenarios}
            ),
            "hesitation_patterns": sorted(
                {scenario.hesitation_pattern for scenario in manifest.scenarios}
            ),
            "noise_conditions": sorted(
                {scenario.noise_condition for scenario in manifest.scenarios}
            ),
            "interaction_conditions": sorted(
                {scenario.interaction_condition for scenario in manifest.scenarios}
            ),
            "intervention_stages": sorted(
                {scenario.intervention_stage for scenario in manifest.scenarios}
            ),
        },
        "limitation": (
            "Generated PCM validates framing, resampling, cadence, and lifecycle only; it is not speech "
            "and cannot estimate transcription accuracy, pedagogy, or child recovery."
        ),
    }


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--execute-live", action="store_true")
    parser.add_argument("--acknowledge-external-api-cost", action="store_true")
    parser.add_argument("--allow-generated-pcm-contract", action="store_true")
    parser.add_argument("--audio-root", type=Path)
    parser.add_argument("--artifact-dir", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--arms", nargs="+", choices=sorted(ARM_MODELS), default=["full", "mini"]
    )
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()
    if args.limit < 0:
        parser.error("limit cannot be negative")
    return args


def main() -> None:
    args = _parse_args()
    manifest_path = args.manifest.resolve()
    manifest = load_json_model(manifest_path, RealtimeManifest)
    data_use_path, data_use = _resolve_data_use(manifest_path, manifest)
    if not args.execute_live:
        print(
            json.dumps(
                _contract_summary(manifest_path, manifest, data_use_path, data_use),
                indent=2,
            )
        )
        return
    if args.output is None:
        raise SystemExit("--output is required with --execute-live")
    if args.artifact_dir is None:
        raise SystemExit("--artifact-dir is required with --execute-live")
    if args.output.exists():
        raise SystemExit(f"refusing to overwrite existing output: {args.output}")
    _assert_live_authorized(
        data_use,
        manifest,
        acknowledge_cost=args.acknowledge_external_api_cost,
    )
    settings = get_settings()
    if not settings.safety_identifier_hmac_secret:
        raise RuntimeError(
            "live Realtime evaluation requires SAFETY_IDENTIFIER_HMAC_SECRET"
        )
    if any(
        scenario.source_type == "consented_child" for scenario in manifest.scenarios
    ):
        if (
            not settings.openai_zdr_approved
            or not settings.child_model_experiments_approved
        ):
            raise RuntimeError(
                "child execution requires OpenAI ZDR and child-experiment approval flags"
            )
    provenance = build_evaluation_provenance(
        manifest_path,
        manifest.metadata,
        data_use_path,
        data_use,
    )
    results = asyncio.run(_run_live(args, manifest, data_use, provenance))
    _write_results(args.output.resolve(), results)
    print(
        json.dumps(
            {
                "run_id": results[0].run_id if results else "",
                "episodes": len(results),
                "evidence_classes": sorted(
                    {result.evidence_class for result in results}
                ),
                "output": str(args.output.resolve()),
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
