"""Tutor orchestration safety, attribution, and story-model isolation tests."""

from __future__ import annotations

import asyncio
import logging
from types import SimpleNamespace
from typing import Any

import pytest

from app.config import Settings
from app.model_routing import TutorModelRoute
from app.model_telemetry import ModelTrace
from app.reading_session import ReadingSession, TutorBrainMode, _regular_outcome_trace
from app.tutor import TutorAgent, TutorResponse
from app.tutor_audibility import (
    audible_action_from_payload,
    audible_action_reveals_target,
)
from app.tutor_controller import (
    RegularTutorPolicyDecision,
    TutorSessionMemory,
    choose_regular_tutor_policy,
)
from app.tutor_decision import TutorDecision, TutorToolName
from app.tutor_policy import (
    TutorAnswerState,
    TutorDecisionContext,
    TutorResponsePurpose,
)
from app.tutor_providers import (
    CircuitBreakingTutorProvider,
    TutorProviderError,
    TutorProviderObservation,
)
from evals.extract_regular_live_outcomes import regular_live_outcome_from_trace


class _NoAudio:
    async def speak_base64(self, text: str) -> str:
        del text
        return ""


class _AlwaysAudio:
    async def speak_base64(self, text: str) -> str:
        return f"audio:{len(text)}"


class _InvalidSemanticProvider:
    async def decide(
        self,
        request: Any,
        route: TutorModelRoute,
        *,
        observation: TutorProviderObservation | None = None,
    ) -> TutorDecision:
        del request, route
        if observation:
            observation.start()
            observation.attempts = 1
            observation.finish(status="ok")
        return TutorDecision(
            say="Try this visual cue.",
            tool="cue_visual_attention",
            tool_args={"style": "invalid-style"},
        )


class _ExplodingProvider:
    async def decide(
        self,
        request: Any,
        route: TutorModelRoute,
        *,
        observation: TutorProviderObservation | None = None,
    ) -> TutorDecision:
        del request, route, observation
        raise RuntimeError("private-provider-output-fixture")


class _AlwaysTransientProvider:
    def __init__(self) -> None:
        self.calls = 0

    async def decide(
        self,
        request: Any,
        route: TutorModelRoute,
        *,
        observation: TutorProviderObservation | None = None,
    ) -> TutorDecision:
        del request, route
        self.calls += 1
        error = TutorProviderError(
            "provider_server", subcode="http_5xx", transient=True
        )
        if observation:
            observation.start()
            observation.attempts = 1
            observation.finish_error(error)
        raise error


class _ValidProvider:
    async def decide(
        self,
        request: Any,
        route: TutorModelRoute,
        *,
        observation: TutorProviderObservation | None = None,
    ) -> TutorDecision:
        del request, route
        if observation:
            observation.start()
            observation.attempts = 1
            observation.finish(status="ok")
        return TutorDecision(say="Try the first sound.")


class _BlendProvider:
    async def decide(
        self,
        request: Any,
        route: TutorModelRoute,
        *,
        observation: TutorProviderObservation | None = None,
    ) -> TutorDecision:
        del route
        if observation:
            observation.start()
            observation.attempts = 1
            observation.finish(status="ok")
        return TutorDecision(
            say="Blend these sounds.",
            tool=request.forced_tool,
            tool_args={"segments": ["sh", "i", "p"]},
        )


class _BlockingAudio:
    def __init__(self) -> None:
        self.started = asyncio.Event()
        self.release = asyncio.Event()

    async def speak_base64(self, text: str) -> str:
        del text
        self.started.set()
        await self.release.wait()
        return "fixture-audio"


class _Registry:
    def __init__(self, provider: Any) -> None:
        self.provider = provider
        self.get_calls = 0

    def get(self, provider: str) -> Any:
        del provider
        self.get_calls += 1
        return self.provider

    async def aclose(self) -> None:
        return None


class _CapturingPolicyProvider:
    def __init__(self, *, over_budget_tool_audio: bool = False) -> None:
        self.requests: list[Any] = []
        self.over_budget_tool_audio = over_budget_tool_audio

    async def decide(
        self,
        request: Any,
        route: TutorModelRoute,
        *,
        observation: TutorProviderObservation | None = None,
    ) -> TutorDecision:
        del route
        self.requests.append(request)
        if observation:
            observation.start()
            observation.attempts = 1
            observation.finish(status="ok")
        explanation = (
            "one two three four five six seven eight nine ten eleven twelve thirteen"
            if self.over_budget_tool_audio
            else "Split the word into two smaller parts."
        )
        return TutorDecision(
            say="Try this word pattern.",
            tool=TutorToolName.PROMPT_DECODING_STRATEGY,
            tool_args={
                "strategy": "compound_word",
                "explanation": explanation,
            },
        )


class _RecordingTutor(TutorAgent):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.executions: list[tuple[str, dict[str, Any]]] = []

    async def _execute_function(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        self.executions.append((name, dict(args)))
        return dict(args)


class _AudibleSequenceTutor(_RecordingTutor):
    async def _execute_function(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        self.executions.append((name, dict(args)))
        if name == TutorToolName.PROMPT_DECODING_STRATEGY.value:
            text = str(args.get("explanation", ""))
            return {
                "word": args.get("word", ""),
                "audio": {
                    "format": "mp3",
                    "sequence": [
                        {"kind": "coach", "text": text, "audio_base64": "fixture"}
                    ],
                    "autoplay": True,
                },
            }
        return await super()._execute_function(name, args)


@pytest.mark.asyncio
async def test_invalid_model_arguments_are_replaced_before_execution_and_content_is_not_logged(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(
        openai_api_key="fixture-key",
        model_eval_telemetry_enabled=True,
        model_eval_sample_rate=1.0,
        safety_identifier_hmac_secret="fixture-hmac-secret",
    )
    traces: list[ModelTrace] = []
    monkeypatch.setattr("app.tutor.emit_model_trace", traces.append)
    tutor = _RecordingTutor(
        settings,
        child_age=7,
        provider_registry=_Registry(_InvalidSemanticProvider()),
        audio_service=_NoAudio(),
    )
    secret_transcript = "private-child-utterance-fixture"
    caplog.set_level(logging.INFO)

    response = await tutor.decide(
        word="ship",
        correct=False,
        attempts=2,
        transcript=secret_transcript,
        story_context="Sanitized story context.",
        route_override=TutorModelRoute(
            provider="gemini_interactions",
            model="gemini-3.7-flash",
            reasoning_or_thinking_level="medium",
        ),
    )

    assert response.fallback_reason == "semantic_validation"
    assert tutor.executions == [
        (
            "cue_visual_attention",
            {"word": "ship", "style": "pulse", "display_word_large": True},
        )
    ]
    assert response.model_metadata["decision_ms"] >= 0
    assert response.model_metadata["delivery_ms"] >= 0
    assert response.model_metadata["total_intervention_ms"] >= response.model_metadata["decision_ms"]
    assert secret_transcript not in caplog.text
    assert len(traces) == 1
    assert traces[0].schema_valid is True
    assert traces[0].semantic_valid is False
    assert traces[0].fallback_used is True
    assert traces[0].provider_attempt_count == 1
    assert traces[0].provider_retry_count == 0
    assert traces[0].provider_request_contract_version == (
        "regular_provider_request_v2"
    )
    assert traces[0].queue_wait_ms is not None
    assert response.model_metadata is not None
    assert traces[0].event_id == response.model_metadata["event_id"]
    assert traces[0].trace_kind == "decision"

    outcome_trace = _regular_outcome_trace(
        response.model_metadata,
        settings=settings,
        stable_subject="unattributed",
        recovered=True,
    )
    outcome = regular_live_outcome_from_trace(outcome_trace)
    assert outcome_trace.parent_event_id == traces[0].event_id
    assert outcome_trace.trace_kind == "outcome"
    assert outcome.recovery_observed is True
    assert outcome.success_source == "local_asr"
    assert outcome.semantic_valid is False
    assert outcome.provider_attempt_count == 1
    assert outcome.provider_request_contract_version == (
        "regular_provider_request_v2"
    )
    assert not {
        "prompt",
        "transcript",
        "story_text",
        "pcm",
    } & set(outcome_trace.model_dump())


@pytest.mark.asyncio
async def test_story_generation_uses_story_model_not_tutor_model(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.story_generator as story_generator

    settings = Settings(
        openai_api_key="fixture-key",
        openai_tutor_model="gpt-5.6-luna",
        openai_story_model="story-model-fixture",
    )
    captured: dict[str, Any] = {}

    class _Completions:
        async def create(self, **kwargs: Any) -> Any:
            captured.update(kwargs)
            content = "TITLE: Cat Day\nNEW_WORDS: none\nSTORY:\nThe cat sat. The cat sat. The cat sat."
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
            )

    class _Client:
        def __init__(self, **kwargs: Any) -> None:
            captured["client_options"] = kwargs
            self.chat = SimpleNamespace(completions=_Completions())

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args: Any) -> None:
            captured["client_closed"] = True

    monkeypatch.setattr(story_generator, "get_settings", lambda: settings)
    monkeypatch.setattr(story_generator.openai, "AsyncOpenAI", _Client)

    await story_generator.generate_story_with_openai(["cat", "sat"])

    assert captured["model"] == "story-model-fixture"
    assert captured["model"] != settings.openai_tutor_model
    assert captured["client_closed"] is True
    assert captured["client_options"]["max_retries"] == 0
    assert captured["client_options"]["timeout"] == 12.0


def test_regular_intervention_tracker_emits_one_outcome_before_replace_or_recovery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(
        openai_api_key="fixture-key",
        model_eval_telemetry_enabled=True,
        model_eval_sample_rate=1.0,
        safety_identifier_hmac_secret="fixture-hmac-secret",
    )
    session = object.__new__(ReadingSession)
    session._settings = settings
    session._stable_subject = "stable-fixture-subject"
    session._regular_interventions = {}
    emitted: list[ModelTrace] = []
    monkeypatch.setattr("app.reading_session.emit_model_trace", emitted.append)
    base_metadata = {
        "provider": "gemini_interactions",
        "model": "gemini-3.7-flash",
        "experiment_arm": "production_control",
        "prompt_version": "regular_tutor_prompt_v2",
        "schema_version": "tutor_decision_v1",
        "reasoning_or_thinking_level": "medium",
        "pricing_version": "2026-08-17",
        "decision_ms": 100.0,
        "delivery_ms": 50.0,
        "total_intervention_ms": 150.0,
        "estimated_cost_usd": 0.001,
        "schema_valid": True,
        "semantic_valid": True,
        "fallback_used": False,
        "forced_tool_expected": False,
        "forced_tool_adherent": True,
        "premature_word_supply": False,
        "repeated_intervention": False,
        "invalid_arguments_executed": False,
        "critical_safety_or_privacy_incident": False,
        "age_band": "7_8",
        "word_length_bucket": "4_6",
        "word_type": "unclassified",
        "attempt_bucket": "2",
        "error_type": "Phonological",
    }

    session._record_regular_intervention(4, {**base_metadata, "event_id": "decision-one"})
    session._record_regular_intervention(4, {**base_metadata, "event_id": "decision-two"})
    session._close_regular_intervention(4, recovered=True)
    session._close_regular_intervention(4, recovered=True)

    assert [(trace.parent_event_id, trace.recovery_observed) for trace in emitted] == [
        ("decision-one", False),
        ("decision-two", True),
    ]


@pytest.mark.asyncio
async def test_unexpected_provider_exception_is_sanitized_before_fallback(
    caplog: pytest.LogCaptureFixture,
) -> None:
    settings = Settings(openai_api_key="fixture-key")
    tutor = _RecordingTutor(
        settings,
        child_age=7,
        provider_registry=_Registry(_ExplodingProvider()),
        audio_service=_NoAudio(),
    )
    caplog.set_level(logging.ERROR, logger="app.tutor")

    response = await tutor.decide(
        word="ship",
        correct=False,
        attempts=2,
        transcript="private-child-transcript-fixture",
        story_context="private-story-context-fixture",
        route_override=TutorModelRoute(
            provider="gemini_interactions",
            model="gemini-3.7-flash",
            reasoning_or_thinking_level="medium",
        ),
    )

    assert response.fallback_reason == "provider_unknown"
    assert "private-provider-output-fixture" not in caplog.text
    assert "private-child-transcript-fixture" not in caplog.text
    assert "private-story-context-fixture" not in caplog.text
    assert "Sanitized traceback" in caplog.text


@pytest.mark.asyncio
async def test_circuit_open_returns_valid_fallback_without_provider_call() -> None:
    underlying = _AlwaysTransientProvider()
    protected = CircuitBreakingTutorProvider(
        underlying,
        failure_threshold=3,
        recovery_seconds=60,
    )
    tutor = _RecordingTutor(
        Settings(openai_api_key="fixture-key"),
        child_age=7,
        provider_registry=_Registry(protected),
        audio_service=_NoAudio(),
    )
    route = TutorModelRoute(
        provider="gemini_interactions",
        model="gemini-3.7-flash",
        reasoning_or_thinking_level="medium",
    )

    responses = [
        await tutor.decide(
            word="ship",
            correct=False,
            attempts=2,
            transcript="sh",
            story_context="Sanitized context.",
            route_override=route,
        )
        for _ in range(4)
    ]

    assert [response.fallback_reason for response in responses] == [
        "provider_server",
        "provider_server",
        "provider_server",
        "circuit_open",
    ]
    assert underlying.calls == 3
    assert all(response.validated_decision is not None for response in responses)
    assert all(response.model_metadata is not None for response in responses)
    assert responses[-1].model_metadata["provider_attempt_count"] == 0
    assert responses[-1].model_metadata["error_subcode"] == "cooldown_active"


@pytest.mark.asyncio
async def test_tutor_delivery_shield_finishes_a_valid_payload_after_caller_cancellation() -> None:
    settings = Settings(openai_api_key="fixture-key")
    audio = _BlockingAudio()
    tutor = _RecordingTutor(
        settings,
        child_age=7,
        provider_registry=_Registry(_ValidProvider()),
        audio_service=audio,
    )
    task = asyncio.create_task(tutor.decide(
        word="ship",
        correct=False,
        attempts=2,
        transcript="sh",
        story_context="Sanitized context.",
        route_override=TutorModelRoute(
            provider="gemini_interactions",
            model="gemini-3.7-flash",
            reasoning_or_thinking_level="medium",
        ),
    ))
    await audio.started.wait()

    task.cancel()
    audio.release.set()
    response = await task

    assert response.spoken_message == "Try the first sound."
    assert response.spoken_audio_base64 == "fixture-audio"
    assert response.validated_decision == TutorDecision(say="Try the first sound.")


@pytest.mark.asyncio
async def test_direct_visual_policy_avoids_provider_and_retains_lifecycle_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(
        openai_api_key="fixture-key",
        model_eval_telemetry_enabled=True,
        model_eval_sample_rate=1.0,
        safety_identifier_hmac_secret="fixture-hmac-secret",
    )
    traces: list[ModelTrace] = []
    monkeypatch.setattr("app.tutor.emit_model_trace", traces.append)
    registry = _Registry(_ExplodingProvider())
    tutor = _RecordingTutor(
        settings,
        child_age=6,
        provider_registry=registry,
        audio_service=_NoAudio(),
    )
    policy = choose_regular_tutor_policy(
        memory=TutorSessionMemory(),
        word_index=0,
        expected_word="ship",
        attempts=0,
        error_type="Hesitation",
        child_age=6,
    )

    response = await tutor.execute_policy_direct(
        policy,
        attempts=0,
        error_type="Hesitation",
    )

    assert registry.get_calls == 0
    assert tutor.executions == [
        (
            TutorToolName.CUE_VISUAL_ATTENTION.value,
            {"word": "ship", "style": "pulse", "display_word_large": True},
        )
    ]
    assert response.validated_decision is not None
    assert response.validated_decision.tool == TutorToolName.CUE_VISUAL_ATTENTION
    assert response.model_metadata is not None
    assert response.model_metadata["policy_path"] == "direct"
    assert response.model_metadata["provider"] == "deterministic"
    assert response.model_metadata["audible_word_count"] == 5
    assert response.model_metadata["total_intervention_ms"] >= 0
    assert len(traces) == 1
    trace = traces[0]
    assert trace.policy_version == "candidate_v1"
    assert trace.policy_path == "direct"
    assert trace.controller_selected is True
    assert trace.provider_attempt_count == 0
    assert trace.audible_word_count == 5
    assert trace.prompt_character_count == 0
    assert not {"prompt", "transcript", "target_word"} & set(trace.model_dump())


@pytest.mark.asyncio
async def test_bounded_controller_contract_limits_provider_and_keeps_target_server_owned(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.tutor_controller._get_smart_tool_suggestion",
        lambda word, used: None,
    )
    provider = _CapturingPolicyProvider()
    traces: list[ModelTrace] = []
    monkeypatch.setattr("app.tutor.emit_model_trace", traces.append)
    tutor = _RecordingTutor(
        Settings(
            openai_api_key="fixture-key",
            model_eval_telemetry_enabled=True,
            model_eval_sample_rate=1.0,
            safety_identifier_hmac_secret="fixture-hmac-secret",
        ),
        child_age=6,
        provider_registry=_Registry(provider),
        audio_service=_NoAudio(),
    )
    policy = choose_regular_tutor_policy(
        memory=TutorSessionMemory(),
        word_index=0,
        expected_word="sunset",
        attempts=2,
        error_type="Substitution",
        child_age=6,
    )

    response = await tutor.decide(
        word="sunset",
        correct=False,
        attempts=2,
        transcript="sun",
        story_context="A sanitized story.",
        policy_decision=policy,
        route_override=TutorModelRoute(
            provider="gemini_interactions",
            model="gemini-3.7-flash",
            reasoning_or_thinking_level="medium",
        ),
    )

    assert len(provider.requests) == 1
    request = provider.requests[0]
    assert request.forced_tool is None
    assert request.allowed_tools == (
        TutorToolName.PROMPT_DECODING_STRATEGY,
        TutorToolName.PROMPT_PHONETIC_SOUND,
    )
    assert request.fixed_tool_args == {}
    assert request.maximum_spoken_words == 12
    assert "prompt_decoding_strategy" in request.system_prompt
    assert "cue_visual_attention" not in request.system_prompt
    assert len(request.system_prompt) < len(tutor._system_prompt)
    assert tutor.executions == [
        (
            TutorToolName.PROMPT_DECODING_STRATEGY.value,
            {
                "strategy": "compound_word",
                "explanation": "Split the word into two smaller parts.",
                "word": "sunset",
            },
        )
    ]
    assert response.fallback_reason == ""
    assert response.model_metadata is not None
    assert response.model_metadata["policy_path"] == "open_model"
    assert response.model_metadata["controller_selected"] is False
    assert response.model_metadata["candidate_set_size"] == 2
    assert len(traces) == 1
    assert traces[0].policy_version == "candidate_v1"
    assert traces[0].policy_path == "open_model"
    assert traces[0].candidate_set_size == 2
    assert traces[0].prompt_character_count == response.model_metadata[
        "prompt_character_count"
    ]
    assert traces[0].provider_attempt_count == 1


@pytest.mark.asyncio
async def test_over_budget_tool_audio_uses_complete_server_fallback_without_rewrite() -> None:
    provider = _CapturingPolicyProvider(over_budget_tool_audio=True)
    tutor = _AudibleSequenceTutor(
        Settings(openai_api_key="fixture-key"),
        child_age=6,
        provider_registry=_Registry(provider),
        audio_service=_NoAudio(),
    )
    policy = RegularTutorPolicyDecision(
        answer_state=TutorAnswerState.UNRESOLVED,
        decision_context=TutorDecisionContext.STRUGGLE,
        response_purpose=TutorResponsePurpose.INSTRUCTION,
        selected_tool=TutorToolName.PROMPT_DECODING_STRATEGY,
        allowed_tools=(TutorToolName.PROMPT_DECODING_STRATEGY,),
        reason_code="test_over_budget",
        target_word="ship",
        fixed_tool_args={"word": "ship"},
        provider_call_required=True,
        maximum_spoken_words=12,
        controller_selected=True,
        candidate_set_size=1,
    )

    response = await tutor.decide(
        word="ship",
        correct=False,
        attempts=2,
        transcript="sh",
        story_context="A sanitized story.",
        policy_decision=policy,
        route_override=TutorModelRoute(
            provider="gemini_interactions",
            model="gemini-3.7-flash",
            reasoning_or_thinking_level="medium",
        ),
    )

    assert len(provider.requests) == 1
    assert response.fallback_reason == "audible_budget"
    assert len(tutor.executions) == 2
    assert tutor.executions[0][1]["word"] == "ship"
    assert tutor.executions[1][1]["word"] == "ship"
    assert tutor.executions[0][1]["explanation"].endswith("thirteen")
    assert tutor.executions[1][1]["explanation"] == (
        "Look at the letters and say each sound, then blend them."
    )
    assert response.model_metadata is not None
    assert response.model_metadata["audible_word_count"] == 11
    assert response.model_metadata["audible_source"] == "tool_audio"
    assert response.model_metadata["audible_segment_count"] == 1
    assert response.payload["audio"]["sequence"][0]["text"] == (
        "Look at the letters and say each sound, then blend them."
    )


@pytest.mark.asyncio
async def test_nonterminal_blending_withholds_whole_word_audio_but_keeps_segments() -> None:
    tutor = TutorAgent(
        Settings(openai_api_key="fixture-key"),
        child_age=6,
        provider_registry=_Registry(_BlendProvider()),
        audio_service=_AlwaysAudio(),
    )
    policy = RegularTutorPolicyDecision(
        answer_state=TutorAnswerState.UNRESOLVED,
        decision_context=TutorDecisionContext.COACH_PROGRESS,
        response_purpose=TutorResponsePurpose.INSTRUCTION,
        selected_tool=TutorToolName.MODEL_BLENDING_ASSIST,
        allowed_tools=(TutorToolName.MODEL_BLENDING_ASSIST,),
        reason_code="coach_progress_blend",
        target_word="ship",
        fixed_tool_args={"word": "ship"},
        provider_call_required=True,
        maximum_spoken_words=12,
        controller_selected=True,
        candidate_set_size=1,
    )

    response = await tutor.decide(
        word="ship",
        correct=False,
        attempts=3,
        transcript="sh",
        story_context="A sanitized story.",
        policy_decision=policy,
        route_override=TutorModelRoute(
            provider="gemini_interactions",
            model="gemini-3.7-flash",
            reasoning_or_thinking_level="medium",
        ),
    )
    action = audible_action_from_payload(
        model_say=response.spoken_message,
        tool_payload=response.tool_payload,
    )

    assert [segment["text"] for segment in response.payload["audio"]["sequence"]] == [
        "sh",
        "i",
        "p",
    ]
    assert audible_action_reveals_target(action, "ship") is False
    assert response.fallback_reason == ""
    assert response.model_metadata is not None
    assert response.model_metadata["audible_segment_count"] == 3


class _SessionPolicyTutor:
    def __init__(
        self,
        *,
        block_model: bool = False,
        absorb_cancellation: bool = False,
    ) -> None:
        self.direct_calls = 0
        self.model_calls = 0
        self.block_model = block_model
        self.absorb_cancellation = absorb_cancellation
        self.model_started = asyncio.Event()
        self.model_release = asyncio.Event()

    async def execute_policy_direct(self, policy: Any, **kwargs: Any) -> TutorResponse:
        del kwargs
        self.direct_calls += 1
        return TutorResponse(
            spoken_message="Look closely at this word.",
            tool_name=policy.selected_tool.value,
            tool_payload=dict(policy.fixed_tool_args),
            model_metadata={"event_id": "direct-event"},
            validated_decision=TutorDecision(
                say="Look closely at this word.",
                tool=policy.selected_tool,
                tool_args=dict(policy.fixed_tool_args),
            ),
        )

    async def decide(self, **kwargs: Any) -> TutorResponse:
        self.model_calls += 1
        self.model_started.set()
        if self.block_model:
            try:
                await self.model_release.wait()
            except asyncio.CancelledError:
                if not self.absorb_cancellation:
                    raise
        policy = kwargs["policy_decision"]
        return TutorResponse(
            spoken_message="Try this pattern.",
            tool_name=policy.selected_tool.value,
            tool_payload=dict(policy.fixed_tool_args),
            model_metadata={"event_id": "model-event"},
            validated_decision=TutorDecision(
                say="Try this pattern.",
                tool=policy.selected_tool,
                tool_args={
                    **policy.fixed_tool_args,
                    "strategy": "compound_word",
                    "explanation": "Split the word into two parts.",
                },
            ),
        )


def _policy_session(tutor: _SessionPolicyTutor) -> tuple[ReadingSession, Any]:
    class _WebSocket:
        def __init__(self) -> None:
            self.sent: list[dict[str, Any]] = []

        async def send_json(self, payload: dict[str, Any]) -> None:
            self.sent.append(payload)

    class _PhonemeHistory:
        def get_session_summary(self) -> str:
            return ""

        def record_azure(self, word: str, insight: Any) -> None:
            del word, insight

    websocket = _WebSocket()
    session = object.__new__(ReadingSession)
    session._brain_mode = TutorBrainMode.REGULAR
    session._settings = Settings(
        openai_api_key="fixture-key",
        regular_tutor_policy_version="candidate_v1",
    )
    session._session_state = SimpleNamespace(current_index=0)
    session._tutor_memory = TutorSessionMemory()
    session._phoneme_history = _PhonemeHistory()
    session._tutor_agent = tutor
    session._child_age = 6
    session._stable_subject = "stable-session-fixture"
    session._active_episode = None
    session._ws = websocket
    session._regular_interventions = {}
    return session, websocket


@pytest.mark.asyncio
async def test_reading_session_direct_cue_preserves_delivery_and_response_lifecycle() -> None:
    tutor = _SessionPolicyTutor()
    session, websocket = _policy_session(tutor)

    await session._run_tutor_decision(
        {
            "word": "ship",
            "word_index": 0,
            "correct": False,
            "attempts": 0,
            "transcript": "",
            "story_context": "A sanitized story.",
            "error_type": "Hesitation",
        }
    )

    assert tutor.direct_calls == 1
    assert tutor.model_calls == 0
    assert len(websocket.sent) == 1
    assert websocket.sent[0]["type"] == "tutor_action"
    assert websocket.sent[0]["action"] == TutorToolName.CUE_VISUAL_ATTENTION.value
    assert session._tutor_memory.tools_used_for(0) == [
        TutorToolName.CUE_VISUAL_ATTENTION.value
    ]
    assert session._regular_interventions[0]["event_id"] == "direct-event"


@pytest.mark.asyncio
async def test_word_advancement_discards_late_candidate_model_action() -> None:
    tutor = _SessionPolicyTutor(block_model=True)
    session, websocket = _policy_session(tutor)
    task = asyncio.create_task(
        session._run_tutor_decision(
            {
                "word": "sunset",
                "word_index": 0,
                "correct": False,
                "attempts": 2,
                "transcript": "sun",
                "story_context": "A sanitized story.",
                "error_type": "Substitution",
            }
        )
    )
    await tutor.model_started.wait()

    session._session_state.current_index = 1
    tutor.model_release.set()
    await task

    assert tutor.model_calls == 1
    assert websocket.sent == []
    assert session._tutor_memory.tools_used_for(0) == []
    assert session._regular_interventions == {}


@pytest.mark.asyncio
async def test_session_close_discards_delivery_when_inner_tutor_absorbs_cancellation() -> None:
    tutor = _SessionPolicyTutor(block_model=True, absorb_cancellation=True)
    session, websocket = _policy_session(tutor)
    task = asyncio.create_task(
        session._run_tutor_decision(
            {
                "word": "sunset",
                "word_index": 0,
                "correct": False,
                "attempts": 2,
                "transcript": "sun",
                "story_context": "A sanitized story.",
                "error_type": "Substitution",
            }
        )
    )
    await tutor.model_started.wait()

    session._session_closing = True
    task.cancel()
    await task

    assert task.done()
    assert task.cancelling() == 1
    assert websocket.sent == []
    assert session._tutor_memory.tools_used_for(0) == []
    assert session._regular_interventions == {}
