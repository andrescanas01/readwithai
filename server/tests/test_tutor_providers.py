"""Current Gemini/OpenAI provider request and failure behavior tests."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from google.genai import errors as genai_errors
from openai import AuthenticationError, BadRequestError, RateLimitError

from app.model_routing import TutorModelRoute
from app.tutor_decision import TutorDecision, TutorDecisionRequest, TutorToolName
from app.tutor_providers import (
    CircuitBreakingTutorProvider,
    GeminiInteractionsTutorProvider,
    OpenAIChatTutorProvider,
    OpenAIResponsesTutorProvider,
    TutorProviderError,
    TutorProviderObservation,
)


def _request(forced_tool: TutorToolName | None = None) -> TutorDecisionRequest:
    return TutorDecisionRequest(
        system_prompt="system fixture",
        user_prompt="user fixture",
        target_word="ship",
        forced_tool=forced_tool,
        safety_identifier="rwai_fixture",
    )


def _route(provider: str, model: str, effort: str) -> TutorModelRoute:
    return TutorModelRoute(
        provider=provider,
        model=model,
        reasoning_or_thinking_level=effort,
    )


class _FakeInteractions:
    def __init__(self, outputs: list[Any]) -> None:
        self.outputs = outputs
        self.calls: list[dict[str, Any]] = []

    async def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        output = self.outputs.pop(0)
        if isinstance(output, BaseException):
            raise output
        return output


@pytest.mark.asyncio
async def test_gemini_uses_interactions_schema_thinking_and_store_false() -> None:
    interactions = _FakeInteractions(
        [
            SimpleNamespace(
                output_text=TutorDecision(say="Try the first sound.").model_dump_json(),
                usage=SimpleNamespace(
                    total_input_tokens=120,
                    total_cached_tokens=20,
                    total_output_tokens=30,
                    total_thought_tokens=10,
                ),
            )
        ]
    )
    client = SimpleNamespace(aio=SimpleNamespace(interactions=interactions))
    provider = GeminiInteractionsTutorProvider(client)
    route = _route("gemini_interactions", "gemini-3.7-flash", "medium")

    observation = TutorProviderObservation()
    decision = await provider.decide(
        _request(TutorToolName.CUE_VISUAL_ATTENTION),
        route,
        observation=observation,
    )

    assert decision.say == "Try the first sound."
    call = interactions.calls[0]
    assert call["model"] == "gemini-3.7-flash"
    assert call["generation_config"] == {"thinking_level": "medium"}
    assert call["store"] is False
    assert call["response_format"]["mime_type"] == "application/json"
    assert call["response_format"]["schema"] == TutorDecision.model_json_schema()
    assert "Set tool exactly to 'cue_visual_attention'" in call["input"]
    assert "previous_interaction_id" not in call
    assert observation.input_tokens == 120
    assert observation.cached_tokens == 20
    assert observation.output_tokens == 40
    assert observation.reasoning_tokens == 10


@pytest.mark.asyncio
async def test_gemini_retries_one_transient_timeout() -> None:
    interactions = _FakeInteractions(
        [
            asyncio.TimeoutError(),
            SimpleNamespace(
                output_text=TutorDecision(say="Try again.").model_dump_json()
            ),
        ]
    )
    client = SimpleNamespace(aio=SimpleNamespace(interactions=interactions))
    provider = GeminiInteractionsTutorProvider(client, timeout_seconds=0.1)
    observation = TutorProviderObservation()

    decision = await provider.decide(
        _request(),
        _route("gemini_interactions", "gemini-3.7-flash", "medium"),
        observation=observation,
    )

    assert decision.say == "Try again."
    assert len(interactions.calls) == 2
    assert observation.attempts == 2
    assert observation.retries == 1
    assert observation.deadline_exhausted is False


@pytest.mark.asyncio
async def test_gemini_does_not_retry_after_total_latency_budget_is_consumed() -> None:
    class SlowInteractions:
        def __init__(self) -> None:
            self.calls = 0

        async def create(self, **kwargs: Any) -> Any:
            del kwargs
            self.calls += 1
            await asyncio.sleep(1)
            return SimpleNamespace(
                output_text=TutorDecision(say="Too late.").model_dump_json()
            )

    interactions = SlowInteractions()
    provider = GeminiInteractionsTutorProvider(
        SimpleNamespace(aio=SimpleNamespace(interactions=interactions)),
        timeout_seconds=0.01,
    )
    observation = TutorProviderObservation()

    with pytest.raises(TutorProviderError) as raised:
        await provider.decide(
            _request(),
            _route("gemini_interactions", "gemini-3.7-flash", "medium"),
            observation=observation,
        )

    assert raised.value.category == "timeout"
    assert interactions.calls == 1
    assert observation.attempts == 1
    assert observation.retries == 0
    assert observation.deadline_exhausted is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("output", "category"),
    [
        (SimpleNamespace(output_text=""), "safety_or_empty_output"),
        (SimpleNamespace(output_text="not-json"), "invalid_schema"),
    ],
)
async def test_gemini_categorizes_safety_and_schema_failures(
    output: Any, category: str
) -> None:
    interactions = _FakeInteractions([output])
    provider = GeminiInteractionsTutorProvider(
        SimpleNamespace(aio=SimpleNamespace(interactions=interactions))
    )
    with pytest.raises(TutorProviderError) as raised:
        await provider.decide(
            _request(),
            _route("gemini_interactions", "gemini-3.7-flash", "medium"),
        )
    assert raised.value.category == category


@pytest.mark.asyncio
async def test_gemini_preserves_cancellation() -> None:
    interactions = _FakeInteractions([asyncio.CancelledError()])
    client = SimpleNamespace(aio=SimpleNamespace(interactions=interactions))
    provider = GeminiInteractionsTutorProvider(client)
    with pytest.raises(asyncio.CancelledError):
        await provider.decide(
            _request(), _route("gemini_interactions", "gemini-3.7-flash", "medium")
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "expected_category", "expected_calls"),
    [
        (429, "rate_limit", 2),
        (401, "authentication", 1),
        (503, "provider_server", 2),
        (400, "other_4xx", 1),
    ],
)
async def test_gemini_categorizes_provider_failures(
    status: int,
    expected_category: str,
    expected_calls: int,
) -> None:
    error = genai_errors.APIError(
        status,
        {"error": {"message": "private-provider-body-fixture"}},
    )
    interactions = _FakeInteractions([error] * expected_calls)
    provider = GeminiInteractionsTutorProvider(
        SimpleNamespace(aio=SimpleNamespace(interactions=interactions))
    )

    with pytest.raises(TutorProviderError) as raised:
        await provider.decide(
            _request(),
            _route("gemini_interactions", "gemini-3.7-flash", "medium"),
        )

    assert raised.value.category == expected_category
    assert str(raised.value) == expected_category
    assert len(interactions.calls) == expected_calls


class _FakeResponses:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        return SimpleNamespace(
            output_text=TutorDecision(say="Look closely.").model_dump_json(),
            usage=SimpleNamespace(
                input_tokens=100,
                input_tokens_details=SimpleNamespace(cached_tokens=25),
                output_tokens=40,
                output_tokens_details=SimpleNamespace(reasoning_tokens=10),
            ),
        )


@pytest.mark.asyncio
async def test_luna_uses_responses_compact_schema_and_no_hosted_tools() -> None:
    responses = _FakeResponses()
    client = SimpleNamespace(responses=responses)
    provider = OpenAIResponsesTutorProvider(client)
    route = _route("openai_responses", "gpt-5.6-luna", "low")

    observation = TutorProviderObservation()
    await provider.decide(
        _request(TutorToolName.CUE_VISUAL_ATTENTION),
        route,
        observation=observation,
    )

    call = responses.calls[0]
    assert call["model"] == "gpt-5.6-luna"
    assert call["reasoning"] == {"effort": "low"}
    assert call["text"]["verbosity"] == "low"
    response_format = call["text"]["format"]
    assert response_format["type"] == "json_schema"
    assert response_format["strict"] is False
    assert response_format["schema"]["additionalProperties"] is False
    assert response_format["schema"]["properties"]["tool_args"] == {
        "type": "object"
    }
    assert "verbosity" not in call
    assert call["store"] is False
    assert "text_format" not in call
    assert call["safety_identifier"] == "rwai_fixture"
    assert "Set tool exactly to 'cue_visual_attention'" in call["input"]
    assert "tools" not in call
    assert observation.response_status == "ok"
    assert observation.input_tokens == 100
    assert observation.cached_tokens == 25
    assert observation.output_tokens == 40
    assert observation.reasoning_tokens == 10


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "error_type", "expected_category", "expected_calls"),
    [
        (429, RateLimitError, "rate_limit", 2),
        (401, AuthenticationError, "authentication", 1),
    ],
)
async def test_luna_categorizes_rate_limit_and_authentication(
    status: int,
    error_type: type[Exception],
    expected_category: str,
    expected_calls: int,
) -> None:
    request = httpx.Request("POST", "https://api.openai.com/v1/responses")
    response = httpx.Response(status, request=request)
    error = error_type("fixture", response=response, body={})

    class FailingResponses:
        def __init__(self) -> None:
            self.calls = 0

        async def create(self, **kwargs: Any) -> Any:
            del kwargs
            self.calls += 1
            raise error

    responses = FailingResponses()
    provider = OpenAIResponsesTutorProvider(SimpleNamespace(responses=responses))
    with pytest.raises(TutorProviderError) as raised:
        await provider.decide(
            _request(),
            _route("openai_responses", "gpt-5.6-luna", "low"),
        )
    assert raised.value.category == expected_category
    assert responses.calls == expected_calls


@pytest.mark.asyncio
async def test_luna_does_not_retry_after_total_latency_budget_is_consumed() -> None:
    class SlowResponses:
        def __init__(self) -> None:
            self.calls = 0

        async def create(self, **kwargs: Any) -> Any:
            del kwargs
            self.calls += 1
            await asyncio.sleep(1)
            return SimpleNamespace(output_parsed=TutorDecision(say="Too late."))

    responses = SlowResponses()
    provider = OpenAIResponsesTutorProvider(
        SimpleNamespace(responses=responses),
        timeout_seconds=0.01,
    )

    with pytest.raises(TutorProviderError) as raised:
        await provider.decide(
            _request(),
            _route("openai_responses", "gpt-5.6-luna", "low"),
        )

    assert raised.value.category == "timeout"
    assert responses.calls == 1


class _FakeCompletions:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def parse(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        message = SimpleNamespace(parsed=TutorDecision(say="Try once more."))
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


@pytest.mark.asyncio
async def test_openai_rollback_is_typed_and_stateless() -> None:
    completions = _FakeCompletions()
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    provider = OpenAIChatTutorProvider(client)

    decision = await provider.decide(
        _request(TutorToolName.CUE_VISUAL_ATTENTION),
        _route("openai_chat", "gpt-4o-mini", "low"),
    )

    assert decision.say == "Try once more."
    call = completions.calls[0]
    assert call["response_format"] is TutorDecision
    assert call["store"] is False
    assert (
        "Set tool exactly to 'cue_visual_attention'"
        in call["messages"][1]["content"]
    )
    assert "temperature" not in call


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("body", "category", "subcode", "parameter"),
    [
        (
            {
                "error": {
                    "code": "unknown_parameter",
                    "param": "verbosity",
                    "message": "private-provider-body-fixture",
                }
            },
            "unsupported_parameter",
            "request_parameter_rejected",
            "verbosity",
        ),
        (
            {
                "error": {
                    "code": "invalid_json_schema",
                    "param": "text.format",
                    "message": "private-provider-body-fixture",
                }
            },
            "invalid_schema",
            "request_schema_rejected",
            "text.format",
        ),
        (
            {
                "error": {
                    "code": "invalid_value",
                    "param": "safety_identifier",
                    "message": "private-provider-body-fixture",
                }
            },
            "identifier_bounds",
            "safety_identifier_rejected",
            "safety_identifier",
        ),
        (
            {
                "error": {
                    "code": "invalid_request",
                    "param": "child-secret-field",
                    "message": "private-provider-body-fixture",
                }
            },
            "other_4xx",
            "http_400",
            "",
        ),
    ],
)
async def test_openai_4xx_errors_use_stable_content_free_attribution(
    body: dict[str, Any],
    category: str,
    subcode: str,
    parameter: str,
) -> None:
    request = httpx.Request("POST", "https://api.openai.com/v1/responses")
    response = httpx.Response(400, request=request)
    error = BadRequestError("private-message", response=response, body=body)

    class FailingResponses:
        async def create(self, **kwargs: Any) -> Any:
            del kwargs
            raise error

    observation = TutorProviderObservation()
    provider = OpenAIResponsesTutorProvider(
        SimpleNamespace(responses=FailingResponses())
    )
    with pytest.raises(TutorProviderError) as raised:
        await provider.decide(
            _request(),
            _route("openai_responses", "gpt-5.6-luna", "low"),
            observation=observation,
        )

    assert raised.value.category == category
    assert raised.value.subcode == subcode
    assert raised.value.status_code == 400
    assert raised.value.parameter_name == parameter
    assert observation.error_category == category
    assert observation.error_subcode == subcode
    assert observation.error_parameter_name == parameter
    serialized_observation = repr(observation)
    assert "private-provider-body-fixture" not in serialized_observation
    assert "private-message" not in serialized_observation
    assert "child-secret-field" not in serialized_observation


class _SequenceDecisionProvider:
    def __init__(self, outcomes: list[TutorDecision | TutorProviderError]) -> None:
        self.outcomes = outcomes
        self.calls = 0

    async def decide(
        self,
        request: TutorDecisionRequest,
        route: TutorModelRoute,
        *,
        observation: TutorProviderObservation | None = None,
    ) -> TutorDecision:
        del request, route
        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, TutorProviderError):
            if observation:
                observation.start()
                observation.attempts = 1
                observation.finish_error(outcome)
            raise outcome
        if observation:
            observation.start()
            observation.attempts = 1
            observation.finish(status="ok")
        return outcome


@pytest.mark.asyncio
async def test_circuit_opens_after_three_transient_failures_and_half_open_success_closes() -> None:
    now = [0.0]

    def transient() -> TutorProviderError:
        return TutorProviderError(
            "provider_server", subcode="http_5xx", transient=True
        )

    underlying = _SequenceDecisionProvider(
        [
            transient(),
            transient(),
            transient(),
            TutorDecision(say="Recovered."),
            TutorDecision(say="Still healthy."),
        ]
    )
    provider = CircuitBreakingTutorProvider(
        underlying,
        failure_threshold=3,
        recovery_seconds=10,
        monotonic=lambda: now[0],
    )
    route = _route("gemini_interactions", "gemini-3.7-flash", "medium")

    for _ in range(3):
        with pytest.raises(TutorProviderError) as raised:
            await provider.decide(_request(), route)
        assert raised.value.category == "provider_server"

    bypass_observation = TutorProviderObservation()
    with pytest.raises(TutorProviderError) as bypassed:
        await provider.decide(
            _request(), route, observation=bypass_observation
        )
    assert bypassed.value.category == "circuit_open"
    assert bypass_observation.attempts == 0
    assert underlying.calls == 3

    now[0] = 10.0
    recovered = await provider.decide(_request(), route)
    healthy = await provider.decide(_request(), route)

    assert recovered.say == "Recovered."
    assert healthy.say == "Still healthy."
    assert underlying.calls == 5


@pytest.mark.asyncio
async def test_concurrent_gemini_routes_do_not_cross_talk() -> None:
    class EchoInteractions:
        def __init__(self) -> None:
            self.calls: list[dict[str, Any]] = []

        async def create(self, **kwargs: Any) -> Any:
            self.calls.append(dict(kwargs))
            await asyncio.sleep(0)
            return SimpleNamespace(
                output_text=json.dumps(
                    {"say": kwargs["model"], "tool": None, "tool_args": {}}
                )
            )

    interactions = EchoInteractions()
    provider = GeminiInteractionsTutorProvider(
        SimpleNamespace(aio=SimpleNamespace(interactions=interactions))
    )
    routes = [
        _route("gemini_interactions", "gemini-3.7-flash", "medium"),
        _route("gemini_interactions", "gemini-3.5-flash-lite", "minimal"),
    ]
    decisions = await asyncio.gather(
        *(provider.decide(_request(), route) for route in routes)
    )

    assert {decision.say for decision in decisions} == {route.model for route in routes}
    assert {
        call["generation_config"]["thinking_level"] for call in interactions.calls
    } == {
        "medium",
        "minimal",
    }
