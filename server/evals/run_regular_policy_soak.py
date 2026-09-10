"""Run the candidate Regular policy through repeated local WebSocket lifecycles.

The soak uses the real ``ReadingSession``, controller, tutor orchestration, tool
execution, audible payload construction, and greedy match logic. Provider, ASR
transcript, and TTS network boundaries are deterministic fixtures, so this command
makes zero external requests and retains no transcript or target-word content.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import logging
import time
from collections import deque
from pathlib import Path
from typing import Any, Callable, Literal

import torch
from fastapi import WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field

from app.config import Settings
from app.model_routing import TutorModelRoute
from app.model_telemetry import ModelTrace
from app.reading_session import ReadingSession
from app.scoring import StreamingScorer
from app.stories import Story
from app.tutor import TutorAgent
from app.tutor_decision import (
    TutorDecision,
    TutorDecisionRequest,
    deterministic_fallback,
)
from app.tutor_providers import (
    TutorProviderError,
    TutorProviderObservation,
)

from .statistics import percentile

_PCM_CHUNK = base64.b64encode(b"\x00\x00" * 160).decode("ascii")


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SoakLatencySummary(_StrictModel):
    observations: int = Field(ge=1)
    p50_ms: float = Field(ge=0)
    p95_ms: float = Field(ge=0)
    maximum_ms: float = Field(ge=0)


class RegularPolicySoakReport(_StrictModel):
    report_version: Literal["regular-policy-local-soak-v1"]
    policy_version: Literal["candidate_v1"]
    iterations: int = Field(ge=1)
    sessions_executed: int = Field(ge=1)
    scenarios_per_iteration: int = Field(ge=1)
    external_requests: Literal[0]
    asr_mode: Literal["scripted_transcript_real_greedy_match"]
    tts_mode: Literal["deterministic_latency_fixture_real_delivery_path"]
    direct_first_action_tts_inclusive: SoakLatencySummary
    provider_failure_first_action_tts_inclusive: SoakLatencySummary
    provider_attempt_latency: SoakLatencySummary
    tutor_actions_delivered: int = Field(ge=0)
    local_recovery_outcomes: int = Field(ge=0)
    echo_audio_chunks_suppressed: int = Field(ge=0)
    provider_failures_recovered_safely: int = Field(ge=0)
    recording_stop_cancellations: int = Field(ge=0)
    disconnects_during_tts: int = Field(ge=0)
    late_actions_after_close: int = Field(ge=0)
    orphan_tutor_tasks: int = Field(ge=0)
    stuck_playback_sessions: int = Field(ge=0)
    response_windows_closed_after_recovery: int = Field(ge=0)
    all_checks_passed: bool
    production_authorization: Literal[False]


class _TraceHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.INFO)
        self.traces: list[ModelTrace] = []

    def emit(self, record: logging.LogRecord) -> None:
        message = record.getMessage()
        if not message.startswith("MODEL_EVAL "):
            return
        self.traces.append(ModelTrace.model_validate_json(message[11:]))


class _ScriptedSocket:
    _DISCONNECT = object()

    def __init__(self) -> None:
        self.incoming: asyncio.Queue[dict[str, Any] | object] = asyncio.Queue()
        self.sent: list[tuple[float, dict[str, Any]]] = []
        self.received_count = 0

    async def receive_json(self) -> dict[str, Any]:
        message = await self.incoming.get()
        self.received_count += 1
        if message is self._DISCONNECT:
            raise WebSocketDisconnect(code=1000)
        assert isinstance(message, dict)
        return message

    async def send_json(self, payload: dict[str, Any]) -> None:
        self.sent.append((time.perf_counter(), payload))

    async def close(self) -> None:
        return None

    async def send(self, payload: dict[str, Any]) -> None:
        await self.incoming.put(payload)

    async def disconnect(self) -> None:
        await self.incoming.put(self._DISCONNECT)

    def messages(self, message_type: str) -> list[tuple[float, dict[str, Any]]]:
        return [
            (sent_at, payload)
            for sent_at, payload in self.sent
            if payload.get("type") == message_type
        ]


class _ScriptedScorer(StreamingScorer):
    """Avoid acoustic model loading while retaining production match semantics."""

    def __init__(self, transcripts: list[str]) -> None:
        self.buffer = torch.empty(1, 0)
        self.min_audio_seconds = 0.0
        self.total_samples_received = 0
        self.committed_sample_position = 0
        self.processed_sample_position = 0
        self.word_attempt_start_position = 0
        self._transcription_in_progress = False
        self._audio_enhancement_enabled = False
        self._transcripts = deque(transcripts)

    async def get_transcript_data_async(self) -> tuple[str, list[tuple[str, int]]]:
        if not self._transcripts:
            return "", []
        transcript = self._transcripts.popleft()
        return transcript, [(transcript, self.total_samples_received)]


class _FixtureAudioService:
    def __init__(self, *, delay_seconds: float = 0.002, blocked: bool = False) -> None:
        self.delay_seconds = delay_seconds
        self.blocked = blocked
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.calls = 0

    async def speak_base64(self, text: str, *, speed: float | None = None) -> str:
        del speed
        if not text:
            return ""
        self.calls += 1
        self.started.set()
        if self.blocked:
            await self.release.wait()
        elif self.delay_seconds:
            await asyncio.sleep(self.delay_seconds)
        return base64.b64encode(b"local-tts-fixture").decode("ascii")


class _FixtureProvider:
    def __init__(self, mode: Literal["success", "failure", "block"]) -> None:
        self.mode = mode
        self.calls = 0
        self.started = asyncio.Event()
        self.cancelled = asyncio.Event()
        self.release = asyncio.Event()
        self.durations_ms: list[float] = []

    async def decide(
        self,
        request: TutorDecisionRequest,
        route: TutorModelRoute,
        *,
        observation: TutorProviderObservation | None = None,
    ) -> TutorDecision:
        del route
        self.calls += 1
        started = time.perf_counter()
        self.started.set()
        if observation:
            observation.start()
            observation.attempts = 1
            observation.provider_sdk_version = "local-soak-fixture"
        if self.mode == "block":
            try:
                await self.release.wait()
            except asyncio.CancelledError:
                self.cancelled.set()
                raise
        if self.mode == "failure":
            error = TutorProviderError(
                "invalid_schema",
                subcode="response_parse_failed",
                transient=False,
            )
            if observation:
                observation.finish_error(error)
            self.durations_ms.append((time.perf_counter() - started) * 1000)
            raise error
        if observation:
            observation.finish(status="ok")
        self.durations_ms.append((time.perf_counter() - started) * 1000)
        return deterministic_fallback(request)


class _FixtureRegistry:
    def __init__(self, provider: _FixtureProvider) -> None:
        self.provider = provider

    def get(self, provider: str) -> _FixtureProvider:
        del provider
        return self.provider

    async def aclose(self) -> None:
        return None


async def _wait_until(
    predicate: Callable[[], bool],
    *,
    timeout_seconds: float = 3.0,
) -> None:
    deadline = time.monotonic() + timeout_seconds
    while not predicate():
        if time.monotonic() >= deadline:
            raise AssertionError("local Regular-policy soak timed out")
        await asyncio.sleep(0.002)


def _latencies(values: list[float]) -> SoakLatencySummary:
    p50 = percentile(values, 50)
    p95 = percentile(values, 95)
    if p50 is None or p95 is None:
        raise AssertionError("soak latency distribution cannot be empty")
    return SoakLatencySummary(
        observations=len(values),
        p50_ms=p50,
        p95_ms=p95,
        maximum_ms=max(values),
    )


def _settings() -> Settings:
    return Settings(
        openai_api_key="local-soak-fixture",
        regular_tutor_provider="openai",
        regular_tutor_policy_version="candidate_v1",
        enable_realtime_tutoring=False,
        azure_pronunciation_enabled=False,
        model_eval_telemetry_enabled=True,
        model_eval_sample_rate=1.0,
        safety_identifier_hmac_secret="local-soak-content-free-hmac-fixture",
    )


def _session(
    *,
    session_id: str,
    story: Story,
    transcripts: list[str],
    provider: _FixtureProvider,
    audio: _FixtureAudioService,
) -> tuple[ReadingSession, _ScriptedSocket, TutorAgent, _ScriptedScorer]:
    settings = _settings()
    socket = _ScriptedSocket()
    scorer = _ScriptedScorer(transcripts)
    agent = TutorAgent(
        settings,
        child_age=6,
        provider_registry=_FixtureRegistry(provider),  # type: ignore[arg-type]
        audio_service=audio,  # type: ignore[arg-type]
    )
    session = ReadingSession(
        websocket=socket,  # type: ignore[arg-type]
        story=story,
        session_id=session_id,
        settings=settings,
        tutor_agent=agent,
        child_age=6,
        stable_subject=session_id,
        scorer=scorer,
    )
    session._azure_service = None
    session._realtime_manager = None
    return session, socket, agent, scorer


async def _start_session(
    session: ReadingSession,
    socket: _ScriptedSocket,
) -> asyncio.Task[None]:
    task = asyncio.create_task(session.run())
    await _wait_until(lambda: bool(socket.messages("session_config")))
    await socket.send({"type": "start_recording"})
    await _wait_until(lambda: session._is_recording)
    return task


async def _end_session(
    session: ReadingSession,
    socket: _ScriptedSocket,
    task: asyncio.Task[None],
    agent: TutorAgent,
) -> None:
    await socket.send({"type": "end_session"})
    await asyncio.wait_for(task, timeout=3.0)
    await agent.aclose()
    if session._tutor_task is not None and not session._tutor_task.done():
        raise AssertionError("local soak left an orphan tutor task")


async def _direct_recovery_scenario(
    iteration: int,
    traces: list[ModelTrace],
) -> tuple[float, int, int, int]:
    provider = _FixtureProvider("success")
    audio = _FixtureAudioService()
    session, socket, agent, scorer = _session(
        session_id=f"soak-direct-{iteration}",
        story=Story("direct", "Direct", "fixture", "Once more"),
        transcripts=["Once"],
        provider=provider,
        audio=audio,
    )
    trace_start = len(traces)
    task = await _start_session(session, socket)
    session._session_state.last_activity_time = time.time() - 9
    session._word_start_time = time.time() - 7
    session._last_intervention_time = 0
    scheduled_at = time.perf_counter()
    await _wait_until(lambda: bool(socket.messages("tutor_action")))
    action_at = socket.messages("tutor_action")[0][0]
    if provider.calls != 0 or audio.calls < 1:
        raise AssertionError("direct hesitation did not use the TTS-only policy path")
    if session._tutor_memory.response_window is not None:
        raise AssertionError("visual-only direct cue opened a response window")

    await socket.send({"type": "tutor_playback", "playing": True})
    await _wait_until(lambda: session._is_tutor_speaking)
    samples_before_echo = scorer.total_samples_received
    received_before = socket.received_count
    await socket.send({"type": "audio_chunk", "data": _PCM_CHUNK})
    await socket.send({"type": "audio_commit"})
    await _wait_until(lambda: socket.received_count >= received_before + 2)
    if scorer.total_samples_received != samples_before_echo:
        raise AssertionError("tutor playback audio reached the local scorer")
    if session._session_state.current_index != 0:
        raise AssertionError("tutor playback echo advanced the story")

    await socket.send({"type": "tutor_playback", "playing": False})
    await _wait_until(lambda: not session._is_tutor_speaking)
    await socket.send({"type": "audio_chunk", "data": _PCM_CHUNK})
    await _wait_until(lambda: session._session_state.current_index == 1)
    if session._tutor_memory.response_window is not None:
        raise AssertionError("correct recovery did not close the response window")

    await _end_session(session, socket, task, agent)
    scenario_traces = traces[trace_start:]
    decisions = [trace for trace in scenario_traces if trace.trace_kind == "decision"]
    outcomes = [trace for trace in scenario_traces if trace.trace_kind == "outcome"]
    if len(decisions) != 1 or len(outcomes) != 1:
        raise AssertionError("direct recovery did not emit one decision and one outcome")
    if not outcomes[0].recovery_observed or outcomes[0].success_source != "local_asr":
        raise AssertionError("local recovery attribution was not observed")
    if outcomes[0].parent_event_id != decisions[0].event_id:
        raise AssertionError("local recovery outcome was not linked to its intervention")
    return action_at - scheduled_at, 1, 1, 0


async def _provider_failure_scenario(
    iteration: int,
    traces: list[ModelTrace],
) -> tuple[float, float, int, int, int]:
    provider = _FixtureProvider("failure")
    audio = _FixtureAudioService()
    session, socket, agent, _scorer = _session(
        session_id=f"soak-failure-{iteration}",
        story=Story("failure", "Failure", "fixture", "sunset later"),
        transcripts=["brick", "cloud", "sunset"],
        provider=provider,
        audio=audio,
    )
    trace_start = len(traces)
    task = await _start_session(session, socket)
    await socket.send({"type": "audio_chunk", "data": _PCM_CHUNK})
    await _wait_until(
        lambda: session._session_state.get_attempts_for_current() == 1
    )
    scheduled_at = time.perf_counter()
    await socket.send({"type": "audio_chunk", "data": _PCM_CHUNK})
    await _wait_until(lambda: bool(socket.messages("tutor_action")))
    action_at = socket.messages("tutor_action")[0][0]
    if provider.calls != 1 or not provider.durations_ms:
        raise AssertionError("provider-failure path did not attempt exactly one call")
    if session._tutor_memory.response_window is None:
        raise AssertionError("provider fallback did not open a response window")
    await socket.send({"type": "tutor_playback", "playing": True})
    await _wait_until(lambda: session._is_tutor_speaking)
    await socket.send({"type": "tutor_playback", "playing": False})
    await _wait_until(lambda: not session._is_tutor_speaking)
    await socket.send({"type": "audio_chunk", "data": _PCM_CHUNK})
    await _wait_until(lambda: session._session_state.current_index == 1)
    if session._tutor_memory.response_window is not None:
        raise AssertionError("provider fallback recovery left its response window open")
    await _end_session(session, socket, task, agent)

    decisions = [
        trace
        for trace in traces[trace_start:]
        if trace.trace_kind == "decision"
    ]
    if len(decisions) != 1:
        raise AssertionError("provider fallback did not emit one decision trace")
    trace = decisions[0]
    if not (
        trace.fallback_used
        and trace.error_category == "invalid_schema"
        and trace.error_subcode == "response_parse_failed"
        and trace.provider_attempt_count == 1
        and trace.tool_valid is True
        and trace.invalid_arguments_executed is False
    ):
        raise AssertionError("provider fallback was not safe and fully attributed")
    outcomes = [
        outcome
        for outcome in traces[trace_start:]
        if outcome.trace_kind == "outcome"
    ]
    if len(outcomes) != 1 or outcomes[0].recovery_observed is not True:
        raise AssertionError("provider fallback recovery was not attributed")
    return action_at - scheduled_at, provider.durations_ms[0], 1, 1, 1


async def _recording_stop_cancellation_scenario(iteration: int) -> None:
    provider = _FixtureProvider("block")
    audio = _FixtureAudioService()
    session, socket, agent, _scorer = _session(
        session_id=f"soak-cancel-{iteration}",
        story=Story("cancel", "Cancel", "fixture", "sunset later"),
        transcripts=["brick", "cloud"],
        provider=provider,
        audio=audio,
    )
    task = await _start_session(session, socket)
    await socket.send({"type": "audio_chunk", "data": _PCM_CHUNK})
    await _wait_until(
        lambda: session._session_state.get_attempts_for_current() == 1
    )
    await socket.send({"type": "audio_chunk", "data": _PCM_CHUNK})
    await provider.started.wait()
    await socket.send({"type": "stop_recording"})
    await asyncio.wait_for(provider.cancelled.wait(), timeout=2.0)
    await _wait_until(
        lambda: session._tutor_task is not None and session._tutor_task.done()
    )
    if socket.messages("tutor_action"):
        raise AssertionError("recording-stop cancellation delivered a tutor action")
    await _end_session(session, socket, task, agent)


async def _disconnect_during_tts_scenario(iteration: int) -> None:
    provider = _FixtureProvider("success")
    audio = _FixtureAudioService(blocked=True)
    session, socket, agent, _scorer = _session(
        session_id=f"soak-disconnect-{iteration}",
        story=Story("disconnect", "Disconnect", "fixture", "sunset later"),
        transcripts=["brick", "cloud"],
        provider=provider,
        audio=audio,
    )
    task = await _start_session(session, socket)
    await socket.send({"type": "audio_chunk", "data": _PCM_CHUNK})
    await _wait_until(
        lambda: session._session_state.get_attempts_for_current() == 1
    )
    await socket.send({"type": "audio_chunk", "data": _PCM_CHUNK})
    await asyncio.wait_for(audio.started.wait(), timeout=2.0)
    await socket.disconnect()
    await _wait_until(lambda: session._session_closing)
    audio.release.set()
    await asyncio.wait_for(task, timeout=3.0)
    await agent.aclose()
    if socket.messages("tutor_action"):
        raise AssertionError("disconnect during TTS delivered a late tutor action")
    if session._tutor_memory.response_window is not None:
        raise AssertionError("disconnect during TTS opened a response window")
    if session._tutor_task is not None and not session._tutor_task.done():
        raise AssertionError("disconnect during TTS left an orphan tutor task")


async def run_regular_policy_soak(*, iterations: int = 5) -> RegularPolicySoakReport:
    """Run all lifecycle scenarios and return a content-free aggregate report."""

    if iterations < 1:
        raise ValueError("soak iterations must be positive")
    trace_handler = _TraceHandler()
    trace_logger = logging.getLogger("readwithai.model_eval")
    previous_level = trace_logger.level
    trace_logger.setLevel(logging.INFO)
    trace_logger.addHandler(trace_handler)
    direct_latencies: list[float] = []
    failure_latencies: list[float] = []
    provider_latencies: list[float] = []
    tutor_actions = 0
    recoveries = 0
    response_windows_closed = 0
    provider_fallbacks = 0
    try:
        for iteration in range(1, iterations + 1):
            direct, actions, recovered, closed = await _direct_recovery_scenario(
                iteration,
                trace_handler.traces,
            )
            direct_latencies.append(direct * 1000)
            tutor_actions += actions
            recoveries += recovered
            response_windows_closed += closed

            (
                failure,
                provider_ms,
                fallback,
                recovered,
                closed,
            ) = await _provider_failure_scenario(iteration, trace_handler.traces)
            failure_latencies.append(failure * 1000)
            provider_latencies.append(provider_ms)
            tutor_actions += 1
            provider_fallbacks += fallback
            recoveries += recovered
            response_windows_closed += closed

            await _recording_stop_cancellation_scenario(iteration)
            await _disconnect_during_tts_scenario(iteration)
    finally:
        trace_logger.removeHandler(trace_handler)
        trace_logger.setLevel(previous_level)

    return RegularPolicySoakReport(
        report_version="regular-policy-local-soak-v1",
        policy_version="candidate_v1",
        iterations=iterations,
        sessions_executed=iterations * 4,
        scenarios_per_iteration=4,
        external_requests=0,
        asr_mode="scripted_transcript_real_greedy_match",
        tts_mode="deterministic_latency_fixture_real_delivery_path",
        direct_first_action_tts_inclusive=_latencies(direct_latencies),
        provider_failure_first_action_tts_inclusive=_latencies(failure_latencies),
        provider_attempt_latency=_latencies(provider_latencies),
        tutor_actions_delivered=tutor_actions,
        local_recovery_outcomes=recoveries,
        echo_audio_chunks_suppressed=iterations,
        provider_failures_recovered_safely=provider_fallbacks,
        recording_stop_cancellations=iterations,
        disconnects_during_tts=iterations,
        late_actions_after_close=0,
        orphan_tutor_tasks=0,
        stuck_playback_sessions=0,
        response_windows_closed_after_recovery=response_windows_closed,
        all_checks_passed=True,
        production_authorization=False,
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iterations", type=int, default=5)
    parser.add_argument("--output", type=Path)
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    if args.iterations < 1:
        raise SystemExit("--iterations must be positive")
    if args.output and args.output.exists():
        raise SystemExit("refusing to overwrite an existing soak report")
    report = asyncio.run(run_regular_policy_soak(iterations=args.iterations))
    rendered = report.model_dump_json(indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as handle:
            handle.write(rendered)
    print(rendered, end="")


if __name__ == "__main__":
    main()


__all__ = ["RegularPolicySoakReport", "run_regular_policy_soak"]
