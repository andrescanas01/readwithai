"""Released OpenAI Realtime protocol and lifecycle contract tests."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from app.config import Settings
from app.model_routing import (
    RealtimeVariant,
    is_realtime_rollout_eligible,
    privacy_preserving_id,
    resolve_realtime_variant,
)
from app.reading_session import (
    ClientRealtimeMetricsPayload,
    ReadingSession,
    TutorBrainMode,
    _client_realtime_episode_trace,
)
from app.realtime.base import RealtimeSessionState, TutoringContext
from app.realtime.openai_provider import OpenAITutoringSession, resample_16k_to_24k
from app.realtime.protocol import build_realtime_session_config
from app.tutor_decision import validate_tutor_tool_arguments
from app.tutor_tools import get_tools_for_openai_realtime


FIXTURES = Path(__file__).parent / "fixtures" / "realtime_ga"


def _fixture(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "openai_api_key": "test-key",
        "enable_realtime_tutoring": True,
        "realtime_rollout_stage": "full_100",
        "realtime_rollout_weight": 1.0,
        "realtime_session_config_timeout_seconds": 0.2,
        "realtime_max_duration_seconds": 5.0,
        "safety_identifier_hmac_secret": "test-hmac-secret",
    }
    values.update(overrides)
    return Settings(**values)


def _variant(model: str = "gpt-realtime-2.1") -> RealtimeVariant:
    return RealtimeVariant(
        model=model,
        reasoning_effort="low",
        voice="coral",
        prompt_version="realtime_prompt_v1_ga",
        protocol_version="openai_realtime_ga_2026_05",
    )


def test_settings_realtime_defaults_are_fail_closed() -> None:
    settings = Settings(openai_api_key=None)

    assert settings.enable_realtime_tutoring is False
    assert settings.realtime_rollout_stage == "disabled_validation"
    assert settings.realtime_rollout_weight == 0.0


def _context() -> TutoringContext:
    return TutoringContext(word="ship", word_index=3, attempts=2, story_title="Fixture")


class _QueueSocket:
    def __init__(self, *, acknowledge: bool = True) -> None:
        self.acknowledge = acknowledge
        self.sent: list[dict[str, Any]] = []
        self.queue: asyncio.Queue[str | None] = asyncio.Queue()
        self.closed = False

    async def send(self, raw: str) -> None:
        event = json.loads(raw)
        self.sent.append(event)
        if self.acknowledge and event.get("type") == "session.update":
            await self.queue.put(json.dumps(_fixture("session_updated.json")))

    async def close(self) -> None:
        if not self.closed:
            self.closed = True
            await self.queue.put(None)

    def __aiter__(self) -> _QueueSocket:
        return self

    async def __anext__(self) -> str:
        item = await self.queue.get()
        if item is None:
            raise StopAsyncIteration
        return item


class _JsonSocket:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_json(self, event: dict[str, Any]) -> None:
        self.sent.append(event)


def _session(**callbacks: Any) -> OpenAITutoringSession:
    return OpenAITutoringSession(
        session_id="fixture-session",
        context=_context(),
        settings=_settings(),
        variant=_variant(),
        **callbacks,
    )


def test_released_session_contract_is_nested_and_shared() -> None:
    config = build_realtime_session_config(
        context=_context(),
        settings=_settings(),
        variant=_variant(),
        create_response=False,
    )
    assert config["type"] == "realtime"
    assert config["model"] == "gpt-realtime-2.1"
    assert config["output_modalities"] == ["audio"]
    assert config["audio"]["input"]["format"] == {"type": "audio/pcm", "rate": 24000}
    assert config["audio"]["input"]["turn_detection"]["silence_duration_ms"] == 1200
    assert config["audio"]["input"]["turn_detection"]["create_response"] is False
    assert config["reasoning"] == {"effort": "low"}
    assert config["tools"] == get_tools_for_openai_realtime(
        include_session_control=True
    )


def test_released_session_contract_uses_validated_audio_settings() -> None:
    settings = _settings(
        realtime_audio_format="audio/pcm", realtime_audio_rate_hz=24000
    )
    config = build_realtime_session_config(
        context=_context(), settings=settings, variant=_variant(), create_response=False
    )

    assert config["audio"]["input"]["format"] == {
        "type": settings.realtime_audio_format,
        "rate": settings.realtime_audio_rate_hz,
    }
    assert config["audio"]["output"]["format"] == config["audio"]["input"]["format"]


def test_every_browser_tool_schema_is_accepted_by_canonical_server_validation() -> None:
    for tool_schema in get_tools_for_openai_realtime(include_session_control=False):
        parameters = tool_schema["parameters"]
        properties = parameters["properties"]
        arguments: dict[str, Any] = {}
        for name in parameters["required"]:
            definition = properties[name]
            if name == "target_word":
                arguments[name] = "ship"
            elif definition["type"] == "string":
                arguments[name] = definition.get("enum", ["fixture"])[0]
            elif definition["type"] == "boolean":
                arguments[name] = True
            elif definition["type"] == "array":
                arguments[name] = ["sh", "ip"]
            else:
                raise AssertionError(
                    f"Unhandled fixture type for {tool_schema['name']}.{name}"
                )

        validated = validate_tutor_tool_arguments(
            tool_schema["name"],
            arguments,
            target_word="ship",
        )
        assert set(arguments).issubset(validated)
        if "target_word" in properties:
            assert validated["target_word"] == "ship"


@pytest.mark.asyncio
async def test_browser_tool_events_receive_server_semantic_validation_before_ui() -> (
    None
):
    reading_session = object.__new__(ReadingSession)
    reading_session._client_realtime_active = True
    reading_session._brain_mode = TutorBrainMode.REALTIME
    reading_session._session_state = SimpleNamespace(expected_word=lambda: "ship")
    forwarded: list[tuple[str, dict[str, Any]]] = []

    async def capture(name: str, arguments: dict[str, Any]) -> None:
        forwarded.append((name, arguments))

    reading_session._on_realtime_tool_call = capture

    await reading_session._handle_message(
        {
            "type": "client_realtime_tool",
            "name": "cue_visual_attention",
            "args": {"style": "invalid-style"},
        }
    )
    assert forwarded == []

    await reading_session._handle_message(
        {
            "type": "client_realtime_tool",
            "name": "cue_visual_attention",
            "args": {"style": "pulse", "display_word_large": True},
        }
    )
    assert forwarded == [
        (
            "cue_visual_attention",
            {"style": "pulse", "display_word_large": True, "word": "ship"},
        )
    ]

    await reading_session._handle_message(
        {
            "type": "client_realtime_tool",
            "name": "end_tutoring_session",
            "args": {"success": True, "reason": "word_correct"},
        }
    )
    assert len(forwarded) == 1


def test_ga_fixture_set_covers_every_consumed_lifecycle_event() -> None:
    event_types: set[str] = set()
    for path in FIXTURES.glob("*.json"):
        payload = json.loads(path.read_text(encoding="utf-8"))
        events = payload if isinstance(payload, list) else [payload]
        event_types.update(event["type"] for event in events)
    assert {
        "session.created",
        "session.updated",
        "response.created",
        "response.output_audio.delta",
        "response.output_audio.done",
        "conversation.item.input_audio_transcription.completed",
        "response.function_call_arguments.delta",
        "response.function_call_arguments.done",
        "response.done",
        "response.cancelled",
        "error",
    } <= event_types


@pytest.mark.asyncio
async def test_start_waits_for_session_updated_and_uses_safety_header(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.realtime.openai_provider as provider_module

    socket = _QueueSocket()
    connection: dict[str, Any] = {}

    async def fake_connect(url: str, **kwargs: Any) -> _QueueSocket:
        connection.update(url=url, **kwargs)
        return socket

    monkeypatch.setattr(provider_module.websockets, "connect", fake_connect)
    endings: list[tuple[bool, str, str]] = []
    session = _session(on_session_end=lambda *args: endings.append(args))
    session.safety_identifier = "rwai_safe_fixture"

    assert await session.start() is True
    assert session.state == RealtimeSessionState.TUTORING
    assert connection["url"].endswith("?model=gpt-realtime-2.1")
    assert connection["additional_headers"] == {
        "Authorization": "Bearer test-key",
        "OpenAI-Safety-Identifier": "rwai_safe_fixture",
    }
    assert [event["type"] for event in socket.sent[:3]] == [
        "session.update",
        "input_audio_buffer.clear",
        "response.create",
    ]
    await session.end(False, "session_cleanup")
    await session.end(False, "session_cleanup")
    assert endings == [(False, "session_cleanup", "none")]
    assert socket.closed is True


@pytest.mark.asyncio
async def test_start_timeout_cleans_up_and_notifies_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.realtime.openai_provider as provider_module

    socket = _QueueSocket(acknowledge=False)

    async def fake_connect(url: str, **kwargs: Any) -> _QueueSocket:
        return socket

    monkeypatch.setattr(provider_module.websockets, "connect", fake_connect)
    endings: list[tuple[bool, str, str]] = []
    session = _session(on_session_end=lambda *args: endings.append(args))
    session.settings = _settings(realtime_session_config_timeout_seconds=0.01)

    assert await session.start() is False
    assert session.state == RealtimeSessionState.CLOSED
    assert endings == [(False, "startup_error", "none")]
    assert socket.closed is True
    assert session._receive_task is None or session._receive_task.done()


@pytest.mark.asyncio
async def test_start_cancellation_closes_socket_and_receive_task(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.realtime.openai_provider as provider_module

    socket = _QueueSocket(acknowledge=False)

    async def fake_connect(url: str, **kwargs: Any) -> _QueueSocket:
        del url, kwargs
        return socket

    monkeypatch.setattr(provider_module.websockets, "connect", fake_connect)
    session = _session()
    task = asyncio.create_task(session.start())
    await asyncio.sleep(0)
    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task
    assert socket.closed is True
    assert session.state == RealtimeSessionState.CLOSED
    assert session._receive_task is None or session._receive_task.done()


@pytest.mark.asyncio
async def test_audio_events_are_validated_and_complete_once() -> None:
    audio: list[bytes] = []
    done: list[bool] = []
    session = _session(
        on_audio_output=audio.append, on_audio_done=lambda: done.append(True)
    )
    session.state = RealtimeSessionState.TUTORING
    for event in _fixture("audio_events.json"):
        await session._handle_event(event)
    await session._handle_event(_fixture("audio_events.json")[-1])
    await session._handle_event(
        {"type": "response.output_audio.delta", "delta": "not-base64"}
    )
    await session._handle_event(
        {"type": "response.output_audio.delta", "delta": ["not-a-string"]}
    )

    assert audio == [b"\x00\x01\x02\x03"]
    assert done == [True]
    assert session.is_model_speaking is False


@pytest.mark.asyncio
async def test_normal_response_lifecycle_transitions_back_to_awaiting() -> None:
    session = _session()
    session.state = RealtimeSessionState.AWAITING_RESPONSE
    session.state_history = [
        RealtimeSessionState.INITIALIZING,
        RealtimeSessionState.CONNECTED,
        RealtimeSessionState.TUTORING,
        RealtimeSessionState.AWAITING_RESPONSE,
    ]
    session.ws = _QueueSocket(acknowledge=False)

    await session._handle_event(
        {
            "type": "response.created",
            "response": {"id": "response-second-turn"},
        }
    )
    await session._handle_event(
        {
            "type": "response.done",
            "response": {
                "id": "response-second-turn",
                "status": "completed",
                "output": [],
            },
        }
    )

    assert session.state == RealtimeSessionState.AWAITING_RESPONSE
    assert session.state_history[-2:] == [
        RealtimeSessionState.TUTORING,
        RealtimeSessionState.AWAITING_RESPONSE,
    ]


@pytest.mark.asyncio
async def test_shutdown_while_audio_is_streaming_closes_receive_task_and_notifies_once() -> (
    None
):
    audio_chunks: list[bytes] = []
    endings: list[tuple[bool, str, str]] = []
    session = _session(
        on_audio_output=audio_chunks.append,
        on_session_end=lambda *args: endings.append(args),
    )
    session.state = RealtimeSessionState.TUTORING
    session.is_model_speaking = True
    socket = _QueueSocket(acknowledge=False)
    session.ws = socket
    session._receive_task = asyncio.create_task(session._receive_loop())
    await socket.queue.put(
        json.dumps(
            {
                "type": "response.output_audio.delta",
                "response_id": "response-streaming",
                "delta": base64.b64encode(b"\x01\x00").decode("ascii"),
            }
        )
    )
    await asyncio.sleep(0)

    await session.end(False, "manual")
    await session.end(False, "manual")

    assert audio_chunks == [b"\x01\x00"]
    assert session.state == RealtimeSessionState.CLOSED
    assert session._receive_task.done()
    assert socket.closed is True
    assert endings == [(False, "manual", "none")]


@pytest.mark.asyncio
async def test_tool_completion_is_deduplicated_across_done_events() -> None:
    calls: list[tuple[str, dict[str, Any]]] = []
    session = _session(on_tool_call=lambda name, args: calls.append((name, dict(args))))
    session.state = RealtimeSessionState.TUTORING
    socket = _QueueSocket(acknowledge=False)
    session.ws = socket

    for event in _fixture("duplicate_tool_events.json"):
        await session._handle_event(event)

    assert calls == [("cue_visual_attention", {"style": "pulse", "word": "ship"})]
    assert (
        sum(event["type"] == "conversation.item.create" for event in socket.sent) == 1
    )
    assert sum(event["type"] == "response.create" for event in socket.sent) == 1
    assert session.metrics.tool_calls == 1
    assert session.metrics.semantic_tool_calls == 1
    assert session.metrics.duplicate_tool_calls == 1


@pytest.mark.asyncio
async def test_invalid_realtime_tool_arguments_never_reach_ui() -> None:
    calls: list[tuple[str, dict[str, Any]]] = []
    session = _session(on_tool_call=lambda name, args: calls.append((name, dict(args))))
    session.state = RealtimeSessionState.TUTORING
    socket = _QueueSocket(acknowledge=False)
    session.ws = socket

    await session._handle_event(
        {
            "type": "response.function_call_arguments.done",
            "call_id": "invalid-tool-fixture",
            "name": "cue_visual_attention",
            "arguments": json.dumps({"style": "not-an-enum"}),
        }
    )

    assert calls == []
    assert session.metrics.tool_calls == 1
    assert session.metrics.invalid_tool_calls == 1
    output = next(
        event for event in socket.sent if event["type"] == "conversation.item.create"
    )
    assert json.loads(output["item"]["output"])["status"] == "rejected"


@pytest.mark.asyncio
async def test_end_tool_requires_content_free_consistent_reason() -> None:
    endings: list[tuple[bool, str, str]] = []
    session = _session(on_session_end=lambda *args: endings.append(args))
    session.state = RealtimeSessionState.TUTORING
    socket = _QueueSocket(acknowledge=False)
    session.ws = socket

    await session._handle_event(
        {
            "type": "response.function_call_arguments.done",
            "call_id": "unsafe_end",
            "name": "end_tutoring_session",
            "arguments": json.dumps(
                {"success": True, "reason": "private child transcript"}
            ),
        }
    )

    assert endings == []
    assert session.metrics.invalid_tool_calls == 1
    assert session.state == RealtimeSessionState.TUTORING


@pytest.mark.asyncio
async def test_empty_transcript_and_unknown_event_do_not_create_turn() -> None:
    session = _session()
    session.state = RealtimeSessionState.TUTORING
    socket = _QueueSocket(acknowledge=False)
    session.ws = socket

    await session._handle_event({"type": "unknown.future.event"})
    await session._handle_event(
        {
            "type": "conversation.item.input_audio_transcription.completed",
            "transcript": "!",
        }
    )
    assert session.turn_count == 0
    assert socket.sent == []


@pytest.mark.asyncio
async def test_segmented_meaningful_transcript_reaches_model_once_after_cooldown() -> (
    None
):
    transcripts: list[tuple[str, bool]] = []
    session = _session(
        on_transcript=lambda text, final: transcripts.append((text, final))
    )
    session.state = RealtimeSessionState.AWAITING_RESPONSE
    session.is_model_speaking = False
    socket = _QueueSocket(acknowledge=False)
    session.ws = socket

    await session._handle_event(
        {
            "type": "conversation.item.input_audio_transcription.completed",
            "transcript": "c ... at",
        }
    )

    assert transcripts == [("c ... at", True)]
    assert session.turn_count == 1
    assert session.metrics.transcription_completed == 1
    assert socket.sent == [
        {
            "type": "response.create",
            "response": {"output_modalities": ["audio"]},
        }
    ]

    session.last_response_ended_at = session.model_speech_ended_at = time.time()
    await session._handle_event(
        {
            "type": "conversation.item.input_audio_transcription.completed",
            "transcript": "echo fixture",
        }
    )
    assert session.turn_count == 1
    assert len(socket.sent) == 1


@pytest.mark.asyncio
async def test_speech_started_stops_forwarded_audio_and_notifies_once() -> None:
    done: list[bool] = []
    session = _session(on_audio_done=lambda: done.append(True))
    session.state = RealtimeSessionState.TUTORING
    session.is_model_speaking = True
    session.audio_was_sent_this_response = True
    session._current_response_id = "response-interrupted"

    event = {"type": "input_audio_buffer.speech_started"}
    await session._handle_event(event)
    await session._handle_event(event)

    assert session._suppress_audio_output is True
    assert session.is_model_speaking is False
    assert done == [True]
    assert len(session.metrics.interruption_stop_latencies_ms) == 1


@pytest.mark.asyncio
async def test_receive_loop_ignores_malformed_json_and_remote_close_notifies_once() -> (
    None
):
    endings: list[tuple[bool, str, str]] = []
    session = _session(on_session_end=lambda *args: endings.append(args))
    session.state = RealtimeSessionState.TUTORING
    socket = _QueueSocket(acknowledge=False)
    session.ws = socket
    await socket.queue.put("not-json")
    await socket.queue.put(json.dumps(["not", "an", "object"]))
    await socket.queue.put(json.dumps({"type": "unknown.future.event"}))
    await socket.queue.put(None)

    await session._receive_loop()

    assert session.state == RealtimeSessionState.CLOSED
    assert endings == [(False, "remote_close", "none")]


@pytest.mark.asyncio
async def test_configuration_error_categorizes_and_closes() -> None:
    endings: list[tuple[bool, str, str]] = []
    session = _session(on_session_end=lambda *args: endings.append(args))
    session.state = RealtimeSessionState.CONNECTED
    session.ws = _QueueSocket(acknowledge=False)

    await session._handle_event(_fixture("config_error.json"))

    assert session._startup_error == "session_configuration_rejected:invalid_request"
    assert session.state == RealtimeSessionState.CLOSED
    assert endings == [(False, "api_error", "none")]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("session_payload", "expected_error"),
    [
        ({}, "session_model_mismatch"),
        ({"type": "realtime"}, "session_model_mismatch"),
        ({"model": "gpt-realtime-2.1"}, "session_type_mismatch"),
        (
            {"type": "transcription", "model": "gpt-realtime-2.1"},
            "session_type_mismatch",
        ),
        ({"type": "realtime", "model": "different-model"}, "session_model_mismatch"),
    ],
)
async def test_malformed_session_acknowledgement_never_marks_provider_ready(
    session_payload: dict[str, Any],
    expected_error: str,
) -> None:
    session = _session()
    session.state = RealtimeSessionState.CONNECTED

    await session._handle_event({"type": "session.updated", "session": session_payload})

    assert session._session_updated.is_set()
    assert session.metrics.session_configuration_success is False
    assert session._startup_error == expected_error


@pytest.mark.asyncio
async def test_provider_controlled_error_fields_never_reach_logs_or_end_reason(
    caplog: pytest.LogCaptureFixture,
) -> None:
    private_provider_text = "private-provider-body-fixture"
    endings: list[tuple[bool, str, str]] = []
    session = _session(on_session_end=lambda *args: endings.append(args))
    session.state = RealtimeSessionState.CONNECTED
    session.ws = _QueueSocket(acknowledge=False)
    caplog.set_level(logging.ERROR, logger="app.realtime.openai_provider")

    await session._handle_event(
        {
            "type": "error",
            "error": {"type": private_provider_text, "code": private_provider_text},
        }
    )

    assert private_provider_text not in caplog.text
    assert session.metrics.end_reason == "api_error"
    assert endings == [(False, "api_error", "none")]


def test_resampler_preserves_pcm_duration_and_sample_width() -> None:
    pcm_100ms = b"\x00\x00" * 1600
    output = resample_16k_to_24k(pcm_100ms)
    assert len(output) == 2400 * 2
    assert len(output) % 2 == 0


def test_hmac_routing_is_stable_and_opaque() -> None:
    settings = _settings(
        realtime_experiment_id="realtime_fixture",
        realtime_experiment_enabled=True,
        realtime_experiment_stage="internal",
        realtime_experiment_salt="fixed-salt",
        realtime_experiment_mini_weight=0.5,
    )
    first = resolve_realtime_variant(settings, "user-42")
    assert resolve_realtime_variant(settings, "user-42") == first
    arms = {
        resolve_realtime_variant(settings, f"user-{index}").experiment_arm
        for index in range(200)
    }
    assert arms == {"control_full", "mini"}
    safety_id = privacy_preserving_id("user-42", "secret", namespace="safety")
    assert safety_id and safety_id.startswith("rwai_") and "user-42" not in safety_id
    assert len(safety_id) == 64


def test_browser_metrics_bind_to_server_route_and_preserve_latency_and_cost() -> None:
    metrics = ClientRealtimeMetricsPayload(
        connection_success=True,
        session_configuration_success=True,
        client_setup_ms=420,
        first_audio_ms=175,
        interruption_stop_ms=12,
        input_tokens=20,
        cached_tokens=5,
        reasoning_tokens=7,
        output_tokens=10,
        input_audio_tokens=100,
        cached_audio_tokens=25,
        output_audio_tokens=50,
        tool_calls=3,
        valid_tool_calls=2,
        semantic_tool_calls=2,
        duplicate_tool_calls=1,
    )

    trace = _client_realtime_episode_trace(
        metrics=metrics,
        context=_context(),
        variant=_variant(),
        settings=_settings(),
        session_id="private-session-fixture",
        request_started_at=1_000,
        session_start_ms=480,
        interruption_stop_ms=95,
        interruption_expected=True,
        success=True,
        reason="asr_detected_correct",
        success_source="local_asr",
    )

    assert trace.transport == "client_webrtc"
    assert trace.model == "gpt-realtime-2.1"
    assert trace.session_start_ms == 480
    assert trace.first_audio_ms == 175
    assert trace.first_audio_or_output_at == pytest.approx(1_000.655)
    assert trace.interruption_stop_ms == 95
    assert trace.estimated_cost_usd == pytest.approx(0.005912)
    assert trace.schema_valid is True
    assert trace.semantic_valid is True
    assert trace.recovery_observed is True
    assert trace.episode_completed is True
    assert trace.session_id_hash != "private-session-fixture"


@pytest.mark.parametrize(
    "payload",
    [
        {"transcript": "content must never enter telemetry"},
        {
            "connection_success": True,
            "session_configuration_success": True,
        },
        {"input_tokens": 1, "cached_tokens": 2},
        {"tool_calls": 1, "valid_tool_calls": 1, "duplicate_tool_calls": 1},
    ],
)
def test_browser_metrics_reject_content_and_impossible_observations(
    payload: dict[str, Any],
) -> None:
    with pytest.raises(ValueError):
        ClientRealtimeMetricsPayload.model_validate(payload)


@pytest.mark.asyncio
async def test_browser_interrupt_waits_for_ack_and_cancels_timeout() -> None:
    reading_session = object.__new__(ReadingSession)
    socket = _JsonSocket()
    traces: list[dict[str, Any]] = []
    reading_session._ws = socket
    reading_session._settings = _settings(realtime_client_side=True)
    reading_session._brain_mode = TutorBrainMode.REALTIME
    reading_session._is_tutor_speaking = True
    reading_session._client_realtime_active = True
    reading_session._client_realtime_end_handled = False
    reading_session._client_realtime_interrupt_started_monotonic = 0.0
    reading_session._client_realtime_interrupt_expected = False
    reading_session._client_realtime_stop_task = None
    reading_session.CLIENT_REALTIME_ACK_TIMEOUT_SECONDS = 0.05
    reading_session._emit_client_realtime_trace = lambda **values: traces.append(values)

    await reading_session._request_client_realtime_stop(
        success=True,
        reason="asr_detected_correct",
        success_source="local_asr",
        measure_interruption=True,
    )
    timeout_task = reading_session._client_realtime_stop_task

    assert timeout_task is not None
    assert timeout_task.done() is False
    assert traces == []
    assert [event["type"] for event in socket.sent] == [
        "client_realtime_interrupt"
    ]

    await reading_session._on_realtime_end(
        True,
        "asr_detected_correct",
        "local_asr",
        client_metrics=ClientRealtimeMetricsPayload(
            connection_success=True,
            session_configuration_success=True,
            client_setup_ms=125,
            interruption_stop_ms=8,
        ),
    )

    assert timeout_task.cancelled() is True
    assert reading_session._client_realtime_active is False
    assert len(traces) == 1
    assert traces[0]["error_override"] == ""
    assert traces[0]["interruption_stop_ms"] is not None
    assert [event["type"] for event in socket.sent] == [
        "client_realtime_interrupt",
        "realtime_mode_end",
    ]


@pytest.mark.asyncio
async def test_browser_interrupt_timeout_forces_one_bounded_failure_end() -> None:
    reading_session = object.__new__(ReadingSession)
    socket = _JsonSocket()
    traces: list[dict[str, Any]] = []
    reading_session._ws = socket
    reading_session._settings = _settings(realtime_client_side=True)
    reading_session._brain_mode = TutorBrainMode.REALTIME
    reading_session._is_tutor_speaking = True
    reading_session._client_realtime_active = True
    reading_session._client_realtime_end_handled = False
    reading_session._client_realtime_interrupt_started_monotonic = 0.0
    reading_session._client_realtime_interrupt_expected = False
    reading_session._client_realtime_stop_task = None
    reading_session.CLIENT_REALTIME_ACK_TIMEOUT_SECONDS = 0
    reading_session._emit_client_realtime_trace = lambda **values: traces.append(values)

    await reading_session._request_client_realtime_stop(
        success=True,
        reason="asr_detected_correct",
        success_source="local_asr",
        measure_interruption=True,
    )
    timeout_task = reading_session._client_realtime_stop_task
    assert timeout_task is not None
    await timeout_task

    assert reading_session._client_realtime_active is False
    assert len(traces) == 1
    assert traces[0]["error_override"] == "client_interrupt_ack_timeout"
    assert [event["type"] for event in socket.sent] == [
        "client_realtime_interrupt",
        "realtime_mode_end",
    ]


def test_dark_realtime_experiment_computes_candidate_without_sending_mini() -> None:
    settings = _settings(
        realtime_experiment_id="realtime-dark-fixture",
        realtime_experiment_enabled=False,
        realtime_experiment_stage="dark_validation",
        realtime_experiment_salt="fixed-salt",
        realtime_experiment_mini_weight=0.5,
    )
    variants = [
        resolve_realtime_variant(settings, f"dark-user-{index}") for index in range(200)
    ]

    assert {variant.candidate_experiment_arm for variant in variants} == {
        "control_full",
        "mini",
    }
    assert {variant.experiment_arm for variant in variants} == {"control_full"}
    assert {variant.model for variant in variants} == {"gpt-realtime-2.1"}
    assert {variant.experiment_stage for variant in variants} == {"dark_validation"}


def test_phase1_rollout_assignment_is_stable_bounded_and_separate_from_model_arm() -> (
    None
):
    settings = _settings(
        realtime_rollout_id="phase1-ga-canary-v1",
        realtime_rollout_stage="canary_5",
        realtime_rollout_weight=0.05,
        realtime_rollout_salt="rollout-salt-fixture",
        realtime_experiment_enabled=False,
    )
    first = is_realtime_rollout_eligible(settings, "user-42")
    assert is_realtime_rollout_eligible(settings, "user-42") is first
    eligible = sum(
        is_realtime_rollout_eligible(settings, f"user-{index}")
        for index in range(2_000)
    )
    assert 70 <= eligible <= 130

    variant = resolve_realtime_variant(settings, "user-42")
    assert variant.rollout_id == "phase1-ga-canary-v1"
    assert variant.rollout_stage == "canary_5"
    assert variant.experiment_id == ""
    assert variant.experiment_arm == "configured_default"
    assert not is_realtime_rollout_eligible(
        _settings(enable_realtime_tutoring=False),
        "user-42",
    )
    assert is_realtime_rollout_eligible(
        _settings(realtime_rollout_stage="full_100", realtime_rollout_weight=1.0),
        "user-42",
    )


def test_realtime_arm_kill_switches_route_only_new_variants_to_enabled_control() -> (
    None
):
    assert (
        resolve_realtime_variant(
            _settings(
                realtime_model="gpt-realtime-2.1-mini", realtime_mini_enabled=False
            ),
            "user-1",
        ).model
        == "gpt-realtime-2.1"
    )
    assert (
        resolve_realtime_variant(
            _settings(realtime_model="gpt-realtime-2.1", realtime_full_enabled=False),
            "user-1",
        ).model
        == "gpt-realtime-2.1-mini"
    )
    with pytest.raises(RuntimeError, match="At least one Realtime model arm"):
        resolve_realtime_variant(
            _settings(realtime_full_enabled=False, realtime_mini_enabled=False),
            "user-1",
        )


@pytest.mark.asyncio
async def test_client_secret_route_uses_ga_endpoint_and_backend_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.realtime_routes as routes

    settings = _settings(realtime_client_side=True)
    monkeypatch.setattr(routes, "get_settings", lambda: settings)
    await routes._client_secret_limiter.reset()
    captured: dict[str, Any] = {}

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, Any]:
            return {
                "value": "ek_fixture",
                "expires_at": 1_800_000_000,
                "session": {"id": "sess_client_fixture"},
            }

    class FakeClient:
        def __init__(self, **kwargs: Any) -> None:
            captured["client_kwargs"] = kwargs

        async def __aenter__(self) -> FakeClient:
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def post(self, url: str, **kwargs: Any) -> FakeResponse:
            captured.update(url=url, **kwargs)
            return FakeResponse()

    monkeypatch.setattr(routes.httpx, "AsyncClient", FakeClient)
    request = routes.RealtimeSessionRequest(word="ship", word_index=3, attempts=2)
    response = await routes.create_realtime_session(request, SimpleNamespace(id=42))

    assert captured["url"] == "https://api.openai.com/v1/realtime/client_secrets"
    assert "OpenAI-Beta" not in captured["headers"]
    assert captured["headers"]["OpenAI-Safety-Identifier"].startswith("rwai_")
    assert captured["json"]["expires_after"]["seconds"] == 60
    assert captured["json"]["session"] == response.session_config
    assert response.model == "gpt-realtime-2.1"
    assert response.rollout_stage == "full_100"
    assert response.client_secret == "ek_fixture"
    assert response.tools == get_tools_for_openai_realtime(include_session_control=True)


def test_client_secret_context_uses_only_coarse_profile_age_and_word_buckets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.realtime_routes as routes

    birthday = routes.date(routes.date.today().year - 7, 1, 1)
    monkeypatch.setattr(
        routes.models,
        "get_user_profile",
        lambda user_id: SimpleNamespace(user_id=user_id, birthday=birthday),
    )

    context = routes._build_context(
        routes.RealtimeSessionRequest(word="cat", word_index=3, attempts=2),
        user_id=42,
    )

    assert context.age_band == "7_8"
    assert context.word_type == "regular_cvc"
    assert "7_8" not in context.to_system_prompt()


@pytest.mark.asyncio
async def test_client_secret_route_returns_the_backend_hmac_assignment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.realtime_routes as routes

    settings = _settings(
        realtime_client_side=True,
        realtime_experiment_enabled=True,
        realtime_experiment_stage="internal",
        realtime_experiment_id="realtime-fixture",
        realtime_experiment_salt="fixed-salt",
        realtime_experiment_mini_weight=0.5,
    )
    monkeypatch.setattr(routes, "get_settings", lambda: settings)
    await routes._client_secret_limiter.reset()
    expected = resolve_realtime_variant(settings, "42")

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, Any]:
            return {
                "value": "ek_fixture",
                "expires_at": 1_800_000_000,
                "session": {"id": "sess_client_fixture"},
            }

    class FakeClient:
        def __init__(self, **kwargs: Any) -> None:
            del kwargs

        async def __aenter__(self) -> FakeClient:
            return self

        async def __aexit__(self, *args: Any) -> None:
            del args

        async def post(self, url: str, **kwargs: Any) -> FakeResponse:
            del url, kwargs
            return FakeResponse()

    monkeypatch.setattr(routes.httpx, "AsyncClient", FakeClient)
    response = await routes.create_realtime_session(
        routes.RealtimeSessionRequest(word="ship", word_index=3, attempts=2),
        SimpleNamespace(id=42),
    )

    assert response.model == expected.model
    assert response.rollout_id == expected.rollout_id
    assert response.rollout_stage == expected.rollout_stage
    assert response.experiment_id == expected.experiment_id
    assert response.experiment_stage == expected.experiment_stage
    assert response.experiment_arm == expected.experiment_arm


@pytest.mark.asyncio
async def test_client_secret_route_rejects_accounts_outside_phase1_rollout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.realtime_routes as routes

    settings = _settings(
        realtime_client_side=True,
        realtime_rollout_id="phase1-ga-canary-v1",
        realtime_rollout_stage="canary_5",
        realtime_rollout_weight=0.05,
        realtime_rollout_salt="rollout-salt-fixture",
    )
    monkeypatch.setattr(routes, "get_settings", lambda: settings)
    excluded_user = next(
        user_id
        for user_id in range(1, 1_000)
        if not is_realtime_rollout_eligible(settings, str(user_id))
    )

    with pytest.raises(Exception) as raised:
        await routes.create_realtime_session(
            routes.RealtimeSessionRequest(word="ship", word_index=3, attempts=2),
            SimpleNamespace(id=excluded_user),
        )

    assert getattr(raised.value, "status_code", None) == 403


def test_client_secret_auth_rejects_missing_or_invalid_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.realtime_routes as routes

    with pytest.raises(Exception) as missing:
        routes._get_authenticated_user(None)
    assert getattr(missing.value, "status_code", None) == 401

    monkeypatch.setattr(routes.auth_module, "get_current_user", lambda token: None)
    with pytest.raises(Exception) as invalid:
        routes._get_authenticated_user("Bearer invalid")
    assert getattr(invalid.value, "status_code", None) == 401


@pytest.mark.asyncio
async def test_client_secret_provider_failure_logs_no_response_body(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    import app.realtime_routes as routes

    private_provider_text = "private-client-secret-response-fixture"
    settings = _settings(realtime_client_side=True)
    monkeypatch.setattr(routes, "get_settings", lambda: settings)
    await routes._client_secret_limiter.reset()

    class FailingResponse:
        def raise_for_status(self) -> None:
            raise ValueError(private_provider_text)

    class FakeClient:
        def __init__(self, **kwargs: Any) -> None:
            del kwargs

        async def __aenter__(self) -> FakeClient:
            return self

        async def __aexit__(self, *args: Any) -> None:
            del args

        async def post(self, url: str, **kwargs: Any) -> FailingResponse:
            del url, kwargs
            return FailingResponse()

    monkeypatch.setattr(routes.httpx, "AsyncClient", FakeClient)
    caplog.set_level(logging.ERROR, logger="app.realtime_routes")

    with pytest.raises(Exception) as raised:
        await routes.create_realtime_session(
            routes.RealtimeSessionRequest(word="ship", word_index=3, attempts=2),
            SimpleNamespace(id=42),
        )

    assert getattr(raised.value, "status_code", None) == 502
    assert private_provider_text not in caplog.text
    assert "Sanitized traceback" in caplog.text
