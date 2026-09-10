"""Async provider adapters that return one structured TutorDecision type."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version
from typing import Any, Callable, Protocol

from google import genai
from google.genai import errors as genai_errors
from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AsyncOpenAI,
    AuthenticationError,
    RateLimitError,
)
from pydantic import ValidationError

from .config import Settings
from .model_routing import TutorModelRoute
from .tutor_decision import TutorDecision, TutorDecisionRequest, TutorToolName

logger = logging.getLogger(__name__)

REGULAR_PROVIDER_REQUEST_CONTRACT_VERSION = "regular_provider_request_v2"


def _package_version(distribution: str) -> str:
    try:
        return version(distribution)
    except PackageNotFoundError:
        return "unknown"


def provider_sdk_version(provider: str) -> str:
    """Return a content-free SDK identity suitable for result provenance."""

    if provider.startswith("openai_"):
        return f"openai=={_package_version('openai')}"
    if provider == "gemini_interactions":
        return f"google-genai=={_package_version('google-genai')}"
    if provider == "deterministic":
        return "server-template"
    return "unknown"


def _remaining_budget_seconds(started: float, budget_seconds: float) -> float:
    return max(0.0, budget_seconds - (time.perf_counter() - started))


def _retry_fits_budget(attempt: int, started: float, budget_seconds: float) -> bool:
    if attempt != 0:
        return False
    minimum_useful_retry = min(1.0, max(0.05, budget_seconds / 4))
    return _remaining_budget_seconds(started, budget_seconds) > minimum_useful_retry


@dataclass
class TutorProviderObservation:
    """Per-call, concurrency-safe provider metadata; never contains prompt content."""

    request_started_at: float = 0.0
    request_completed_at: float = 0.0
    duration_ms: float = 0.0
    attempts: int = 0
    retries: int = 0
    deadline_exhausted: bool = False
    queue_wait_ms: float = 0.0
    fallback_ready_ms: float = 0.0
    response_status: str = ""
    error_category: str = ""
    error_subcode: str = ""
    error_status_code: int | None = None
    error_parameter_name: str = ""
    error_transient: bool = False
    provider_request_contract_version: str = (
        REGULAR_PROVIDER_REQUEST_CONTRACT_VERSION
    )
    provider_sdk_version: str = ""
    input_tokens: int = 0
    cached_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0

    def start(self) -> None:
        self.request_started_at = time.time()
        self.response_status = "started"

    def finish(self, *, status: str, error_category: str = "") -> None:
        self.request_completed_at = time.time()
        self.duration_ms = max(
            0.0, (self.request_completed_at - self.request_started_at) * 1000
        )
        self.response_status = status
        self.error_category = error_category
        self.retries = max(0, self.attempts - 1)

    def finish_error(self, error: "TutorProviderError") -> None:
        self.finish(status="error", error_category=error.category)
        self.error_subcode = error.subcode
        self.error_status_code = error.status_code
        self.error_parameter_name = error.parameter_name
        self.error_transient = error.transient
        self.deadline_exhausted = error.deadline_exhausted


def _read_path(value: Any, *path: str, default: int = 0) -> int:
    current = value
    for name in path:
        if current is None:
            return default
        if isinstance(current, dict):
            current = current.get(name)
        else:
            current = getattr(current, name, None)
    return current if isinstance(current, int) and current >= 0 else default


def _observe_openai_usage(
    response: Any, observation: TutorProviderObservation | None
) -> None:
    if observation is None:
        return
    usage = getattr(response, "usage", None)
    observation.input_tokens = _read_path(usage, "input_tokens") or _read_path(
        usage, "prompt_tokens"
    )
    observation.cached_tokens = _read_path(
        usage, "input_tokens_details", "cached_tokens"
    ) or _read_path(usage, "prompt_tokens_details", "cached_tokens")
    observation.output_tokens = _read_path(usage, "output_tokens") or _read_path(
        usage, "completion_tokens"
    )
    observation.reasoning_tokens = _read_path(
        usage, "output_tokens_details", "reasoning_tokens"
    ) or _read_path(usage, "completion_tokens_details", "reasoning_tokens")


def _observe_gemini_usage(
    interaction: Any, observation: TutorProviderObservation | None
) -> None:
    if observation is None:
        return
    usage = getattr(interaction, "usage", None) or getattr(
        interaction, "usage_metadata", None
    )
    observation.input_tokens = _read_path(
        usage, "total_input_tokens"
    ) or _read_path(usage, "prompt_token_count")
    observation.cached_tokens = _read_path(
        usage, "total_cached_tokens"
    ) or _read_path(usage, "cached_content_token_count")
    response_tokens = _read_path(usage, "total_output_tokens") or _read_path(
        usage, "response_token_count"
    ) or _read_path(
        usage, "candidates_token_count"
    )
    observation.reasoning_tokens = _read_path(
        usage, "total_thought_tokens"
    ) or _read_path(
        usage, "thoughts_token_count"
    )
    # Gemini bills thinking tokens in addition to visible response tokens. The shared
    # cost calculator expects output_tokens to include reasoning, while retaining the
    # separate count for analysis so it is not added a second time.
    observation.output_tokens = response_tokens + observation.reasoning_tokens


class TutorProviderError(RuntimeError):
    """Stable content-free provider failure attribution."""

    def __init__(
        self,
        category: str,
        *,
        subcode: str = "",
        status_code: int | None = None,
        parameter_name: str = "",
        transient: bool = False,
        deadline_exhausted: bool = False,
    ) -> None:
        super().__init__(category)
        self.category = category
        self.subcode = subcode or category
        self.status_code = status_code
        self.parameter_name = parameter_name
        self.transient = transient
        self.deadline_exhausted = deadline_exhausted


class TutorDecisionProvider(Protocol):
    async def decide(
        self,
        request: TutorDecisionRequest,
        route: TutorModelRoute,
        *,
        observation: TutorProviderObservation | None = None,
    ) -> TutorDecision: ...


def _openai_error(error: Exception) -> TutorProviderError:
    if isinstance(error, asyncio.TimeoutError | APITimeoutError):
        return TutorProviderError(
            "timeout",
            subcode="shared_deadline_exhausted",
            transient=True,
            deadline_exhausted=True,
        )
    if isinstance(error, RateLimitError):
        return TutorProviderError(
            "rate_limit",
            subcode="http_429",
            status_code=429,
            transient=True,
        )
    if isinstance(error, AuthenticationError):
        return TutorProviderError(
            "authentication", subcode="http_401", status_code=401
        )
    if isinstance(error, APIConnectionError):
        return TutorProviderError(
            "network", subcode="connection_error", transient=True
        )
    if isinstance(error, APIStatusError):
        status_code = error.status_code
        if status_code >= 500:
            return TutorProviderError(
                "provider_server",
                subcode="http_5xx",
                status_code=status_code,
                transient=True,
            )
        body = getattr(error, "body", None)
        detail = body.get("error", body) if isinstance(body, dict) else {}
        code = detail.get("code") if isinstance(detail, dict) else None
        raw_parameter = detail.get("param") if isinstance(detail, dict) else None
        parameter = _known_request_parameter(raw_parameter)
        if status_code == 404 or parameter == "model":
            category, subcode = "model_access", "model_unavailable"
        elif parameter == "safety_identifier":
            category, subcode = "identifier_bounds", "safety_identifier_rejected"
        elif parameter in {"response_format", "text.format", "schema"} or code in {
            "invalid_json_schema",
            "invalid_schema",
        }:
            category, subcode = "invalid_schema", "request_schema_rejected"
        elif code in {"unknown_parameter", "unsupported_parameter"}:
            category, subcode = "unsupported_parameter", "request_parameter_rejected"
        elif status_code == 403:
            category, subcode = "model_access", "http_403"
        else:
            category, subcode = "other_4xx", f"http_{status_code}"
        return TutorProviderError(
            category,
            subcode=subcode,
            status_code=status_code,
            parameter_name=parameter,
        )
    return TutorProviderError("provider_unknown", subcode="uncategorized_exception")


def _gemini_error(error: Exception) -> TutorProviderError:
    if isinstance(error, asyncio.TimeoutError):
        return TutorProviderError(
            "timeout",
            subcode="shared_deadline_exhausted",
            transient=True,
            deadline_exhausted=True,
        )
    if isinstance(error, genai_errors.APIError):
        code = getattr(error, "code", None)
        if code == 429:
            return TutorProviderError(
                "rate_limit",
                subcode="http_429",
                status_code=429,
                transient=True,
            )
        if code == 401:
            return TutorProviderError(
                "authentication", subcode="http_401", status_code=401
            )
        if code == 403:
            return TutorProviderError(
                "model_access", subcode="http_403", status_code=403
            )
        if code == 404:
            return TutorProviderError(
                "model_access", subcode="model_unavailable", status_code=404
            )
        if isinstance(code, int) and code >= 500:
            return TutorProviderError(
                "provider_server",
                subcode="http_5xx",
                status_code=code,
                transient=True,
            )
        status = str(getattr(error, "status", "")).casefold()
        subcode = "invalid_argument" if status == "invalid_argument" else f"http_{code}"
        return TutorProviderError(
            "other_4xx", subcode=subcode, status_code=code
        )
    return TutorProviderError("provider_unknown", subcode="uncategorized_exception")


_KNOWN_REQUEST_PARAMETERS = frozenset(
    {
        "generation_config",
        "input",
        "instructions",
        "max_output_tokens",
        "model",
        "reasoning",
        "response_format",
        "safety_identifier",
        "schema",
        "store",
        "system_instruction",
        "text",
        "text.format",
        "text.verbosity",
        "timeout",
        "verbosity",
    }
)


def _known_request_parameter(value: Any) -> str:
    """Allow-list request parameter labels; never retain arbitrary provider text."""

    return value if isinstance(value, str) and value in _KNOWN_REQUEST_PARAMETERS else ""


def _provider_user_prompt(request: TutorDecisionRequest) -> str:
    """Project normalized request constraints into every provider input."""

    if request.policy_version == "baseline":
        if request.forced_tool is None:
            return request.user_prompt
        return (
            f"{request.user_prompt}\n\n"
            f"REQUIRED TOOL CONSTRAINT: Set tool exactly to '{request.forced_tool.value}'. "
            "Do not choose a different tool and use only its canonical arguments."
        )
    constraints = [request.user_prompt]
    if request.allowed_tools:
        allowed = ", ".join(tool.value for tool in request.allowed_tools)
        constraints.append(f"ALLOWED TOOLS: {allowed}.")
    if request.forced_tool is not None:
        constraints.append(
            f"REQUIRED TOOL: Set tool exactly to '{request.forced_tool.value}'."
        )
    if request.fixed_tool_args:
        constraints.append(
            "SERVER-OWNED ARGUMENTS: Copy these values exactly: "
            + json.dumps(
                request.fixed_tool_args,
                ensure_ascii=True,
                separators=(",", ":"),
                sort_keys=True,
            )
            + "."
        )
    constraints.append(
        "Return one complete sentence with at most "
        f"{request.maximum_spoken_words} spoken words."
    )
    return "\n\n".join(constraints)


def _openai_tutor_text_config() -> dict[str, Any]:
    """Build the compact Responses schema; application validation remains authoritative.

    OpenAI strict schemas cannot represent the provider-neutral free-key ``tool_args``
    object without expanding every tutor tool into a large union. The API constrains the
    top-level decision here, then ``TutorDecision`` and the canonical per-tool validator
    reject malformed or unauthorized arguments before execution.
    """

    return {
        "verbosity": "low",
        "format": {
            "type": "json_schema",
            "name": "TutorDecision",
            "strict": False,
            "schema": {
                "type": "object",
                "properties": {
                    "say": {"type": "string", "minLength": 1, "maxLength": 500},
                    "tool": {
                        "anyOf": [
                            {
                                "type": "string",
                                "enum": [tool.value for tool in TutorToolName],
                            },
                            {"type": "null"},
                        ]
                    },
                    "tool_args": {"type": "object"},
                },
                "required": ["say", "tool", "tool_args"],
                "additionalProperties": False,
            },
        },
    }


class GeminiInteractionsTutorProvider:
    """Gemini 3.x Interactions adapter with stateless structured output."""

    def __init__(self, client: Any, *, timeout_seconds: float = 15.0) -> None:
        self._client = client
        self._timeout_seconds = timeout_seconds

    async def decide(
        self,
        request: TutorDecisionRequest,
        route: TutorModelRoute,
        *,
        observation: TutorProviderObservation | None = None,
    ) -> TutorDecision:
        started = time.perf_counter()
        if observation:
            observation.start()
            observation.provider_sdk_version = provider_sdk_version(route.provider)
        for attempt in range(2):
            if observation:
                observation.attempts = attempt + 1
            try:
                remaining = _remaining_budget_seconds(started, self._timeout_seconds)
                if remaining <= 0:
                    raise TutorProviderError(
                        "timeout",
                        subcode="shared_deadline_exhausted",
                        transient=True,
                        deadline_exhausted=True,
                    )
                interaction = await asyncio.wait_for(
                    self._client.aio.interactions.create(
                        model=route.model,
                        input=_provider_user_prompt(request),
                        system_instruction=request.system_prompt,
                        generation_config={
                            "thinking_level": route.reasoning_or_thinking_level,
                        },
                        response_format={
                            "type": "text",
                            "mime_type": "application/json",
                            "schema": TutorDecision.model_json_schema(),
                        },
                        store=False,
                    ),
                    timeout=remaining,
                )
                output_text = getattr(interaction, "output_text", None)
                if not isinstance(output_text, str) or not output_text:
                    raise TutorProviderError("safety_or_empty_output")
                decision = TutorDecision.model_validate_json(output_text)
                _observe_gemini_usage(interaction, observation)
                if observation:
                    observation.finish(status="ok")
                logger.info(
                    "Tutor provider success provider=gemini_interactions model=%s schema=%s duration_ms=%.1f",
                    route.model,
                    request.schema_version,
                    (time.perf_counter() - started) * 1000,
                )
                return decision
            except asyncio.CancelledError:
                raise
            except ValidationError as exc:
                if observation:
                    observation.finish_error(
                        TutorProviderError(
                            "invalid_schema", subcode="response_parse_failed"
                        )
                    )
                raise TutorProviderError(
                    "invalid_schema", subcode="response_parse_failed"
                ) from exc
            except TutorProviderError as exc:
                if exc.transient and _retry_fits_budget(
                    attempt,
                    started,
                    self._timeout_seconds,
                ):
                    continue
                if observation:
                    observation.finish_error(exc)
                raise
            except Exception as exc:
                categorized = _gemini_error(exc)
                if categorized.transient and _retry_fits_budget(
                    attempt,
                    started,
                    self._timeout_seconds,
                ):
                    continue
                if observation:
                    observation.finish_error(categorized)
                raise categorized from exc
        raise TutorProviderError("provider_unknown")


class OpenAIResponsesTutorProvider:
    """GPT-5.6 Luna adapter using Responses JSON plus application validation."""

    def __init__(self, client: AsyncOpenAI, *, timeout_seconds: float = 15.0) -> None:
        self._client = client
        self._timeout_seconds = timeout_seconds

    async def decide(
        self,
        request: TutorDecisionRequest,
        route: TutorModelRoute,
        *,
        observation: TutorProviderObservation | None = None,
    ) -> TutorDecision:
        started = time.perf_counter()
        if observation:
            observation.start()
            observation.provider_sdk_version = provider_sdk_version(route.provider)
        for attempt in range(2):
            if observation:
                observation.attempts = attempt + 1
            try:
                remaining = _remaining_budget_seconds(started, self._timeout_seconds)
                if remaining <= 0:
                    raise TutorProviderError(
                        "timeout",
                        subcode="shared_deadline_exhausted",
                        transient=True,
                        deadline_exhausted=True,
                    )
                kwargs: dict[str, Any] = {
                    "model": route.model,
                    "instructions": request.system_prompt,
                    "input": _provider_user_prompt(request),
                    "reasoning": {"effort": route.reasoning_or_thinking_level},
                    "text": _openai_tutor_text_config(),
                    "store": False,
                    "max_output_tokens": 800,
                    "timeout": remaining,
                }
                if request.safety_identifier:
                    kwargs["safety_identifier"] = request.safety_identifier
                response = await asyncio.wait_for(
                    self._client.responses.create(**kwargs),
                    timeout=remaining,
                )
                output_text = getattr(response, "output_text", None)
                if not isinstance(output_text, str) or not output_text:
                    raise TutorProviderError("safety_or_empty_output")
                decision = TutorDecision.model_validate_json(output_text)
                _observe_openai_usage(response, observation)
                if observation:
                    observation.finish(status="ok")
                logger.info(
                    "Tutor provider success provider=openai_responses model=%s schema=%s duration_ms=%.1f",
                    route.model,
                    request.schema_version,
                    (time.perf_counter() - started) * 1000,
                )
                return decision
            except asyncio.CancelledError:
                raise
            except TutorProviderError as exc:
                if exc.transient and _retry_fits_budget(
                    attempt,
                    started,
                    self._timeout_seconds,
                ):
                    continue
                if observation:
                    observation.finish_error(exc)
                raise
            except ValidationError as exc:
                if observation:
                    observation.finish_error(
                        TutorProviderError(
                            "invalid_schema", subcode="response_parse_failed"
                        )
                    )
                raise TutorProviderError(
                    "invalid_schema", subcode="response_parse_failed"
                ) from exc
            except Exception as exc:
                categorized = _openai_error(exc)
                if categorized.transient and _retry_fits_budget(
                    attempt,
                    started,
                    self._timeout_seconds,
                ):
                    continue
                if observation:
                    observation.finish_error(categorized)
                raise categorized from exc
        raise TutorProviderError("provider_unknown")


class OpenAIChatTutorProvider:
    """Typed gpt-4o-mini rollback adapter; no brace extraction is retained."""

    def __init__(self, client: AsyncOpenAI, *, timeout_seconds: float = 15.0) -> None:
        self._client = client
        self._timeout_seconds = timeout_seconds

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
            observation.provider_sdk_version = provider_sdk_version(route.provider)
        try:
            kwargs: dict[str, Any] = {
                "model": route.model,
                "messages": [
                    {"role": "system", "content": request.system_prompt},
                    {"role": "user", "content": _provider_user_prompt(request)},
                ],
                "response_format": TutorDecision,
                "store": False,
                "timeout": self._timeout_seconds,
            }
            if request.safety_identifier:
                kwargs["safety_identifier"] = request.safety_identifier
            response = await self._client.chat.completions.parse(**kwargs)
            decision = response.choices[0].message.parsed
            if not isinstance(decision, TutorDecision):
                raise TutorProviderError("safety_or_empty_output")
            _observe_openai_usage(response, observation)
            if observation:
                observation.finish(status="ok")
            return decision
        except asyncio.CancelledError:
            raise
        except TutorProviderError as exc:
            if observation:
                observation.finish_error(exc)
            raise
        except ValidationError as exc:
            if observation:
                observation.finish_error(
                    TutorProviderError(
                        "invalid_schema", subcode="response_parse_failed"
                    )
                )
            raise TutorProviderError(
                "invalid_schema", subcode="response_parse_failed"
            ) from exc
        except Exception as exc:
            categorized = _openai_error(exc)
            if observation:
                observation.finish_error(categorized)
            raise categorized from exc


@dataclass
class _CircuitState:
    consecutive_transient_failures: int = 0
    opened_at: float | None = None
    half_open_in_flight: bool = False


class CircuitBreakingTutorProvider:
    """Route-aware per-process circuit breaker around one provider adapter."""

    def __init__(
        self,
        provider: TutorDecisionProvider,
        *,
        failure_threshold: int = 3,
        recovery_seconds: float = 10.0,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        if failure_threshold < 1:
            raise ValueError("failure_threshold must be positive")
        if recovery_seconds <= 0:
            raise ValueError("recovery_seconds must be positive")
        self._provider = provider
        self._failure_threshold = failure_threshold
        self._recovery_seconds = recovery_seconds
        self._monotonic = monotonic
        self._states: dict[str, _CircuitState] = {}
        self._lock = asyncio.Lock()

    async def _admit(self, model: str) -> tuple[bool, TutorProviderError | None]:
        async with self._lock:
            state = self._states.setdefault(model, _CircuitState())
            if state.opened_at is None:
                return False, None
            elapsed = self._monotonic() - state.opened_at
            if elapsed < self._recovery_seconds:
                return False, TutorProviderError(
                    "circuit_open", subcode="cooldown_active"
                )
            if state.half_open_in_flight:
                return False, TutorProviderError(
                    "circuit_open", subcode="recovery_probe_in_flight"
                )
            state.half_open_in_flight = True
            return True, None

    async def _record_success(self, model: str) -> None:
        async with self._lock:
            self._states[model] = _CircuitState()

    async def _record_failure(
        self,
        model: str,
        error: TutorProviderError,
        *,
        was_probe: bool,
    ) -> None:
        async with self._lock:
            state = self._states.setdefault(model, _CircuitState())
            state.half_open_in_flight = False
            if error.transient:
                state.consecutive_transient_failures += 1
                if (
                    state.consecutive_transient_failures
                    >= self._failure_threshold
                ):
                    state.opened_at = self._monotonic()
            elif was_probe:
                # A failed recovery probe remains contained. Non-transient failures
                # during ordinary closed operation are handled by runner preflight.
                state.opened_at = self._monotonic()

    @staticmethod
    def _observe_bypass(
        observation: TutorProviderObservation | None,
        error: TutorProviderError,
        provider: str,
    ) -> None:
        if observation is None:
            return
        observation.start()
        observation.attempts = 0
        observation.provider_sdk_version = provider_sdk_version(provider)
        observation.finish_error(error)

    async def decide(
        self,
        request: TutorDecisionRequest,
        route: TutorModelRoute,
        *,
        observation: TutorProviderObservation | None = None,
    ) -> TutorDecision:
        was_probe, bypass = await self._admit(route.model)
        if bypass is not None:
            self._observe_bypass(observation, bypass, route.provider)
            raise bypass
        try:
            decision = await self._provider.decide(
                request,
                route,
                observation=observation,
            )
        except TutorProviderError as error:
            await self._record_failure(route.model, error, was_probe=was_probe)
            raise
        else:
            await self._record_success(route.model)
            return decision


class TutorProviderRegistry:
    """Own managed clients while keeping provider calls concurrency-safe."""

    def __init__(self, settings: Settings) -> None:
        self._openai_client = AsyncOpenAI(api_key=settings.openai_api_key)
        self._gemini_client = (
            genai.Client(api_key=settings.gemini_api_key)
            if settings.gemini_api_key
            else None
        )
        raw_providers: dict[str, TutorDecisionProvider] = {
            "openai_responses": OpenAIResponsesTutorProvider(
                self._openai_client,
                timeout_seconds=settings.regular_tutor_timeout_seconds,
            ),
            "openai_chat": OpenAIChatTutorProvider(
                self._openai_client,
                timeout_seconds=settings.regular_tutor_timeout_seconds,
            ),
        }
        if self._gemini_client:
            raw_providers["gemini_interactions"] = GeminiInteractionsTutorProvider(
                self._gemini_client,
                timeout_seconds=settings.regular_tutor_timeout_seconds,
            )
        self._providers = {
            name: CircuitBreakingTutorProvider(
                provider,
                failure_threshold=settings.regular_tutor_circuit_failure_threshold,
                recovery_seconds=settings.regular_tutor_circuit_recovery_seconds,
            )
            for name, provider in raw_providers.items()
        }
        self._closed = False
        self._close_lock = asyncio.Lock()

    def get(self, provider: str) -> TutorDecisionProvider:
        try:
            return self._providers[provider]
        except KeyError as exc:
            raise TutorProviderError("provider_not_configured") from exc

    async def aclose(self) -> None:
        async with self._close_lock:
            if self._closed:
                return
            self._closed = True
            if self._gemini_client:
                await self._gemini_client.aio.aclose()
            await self._openai_client.close()


__all__ = [
    "CircuitBreakingTutorProvider",
    "GeminiInteractionsTutorProvider",
    "OpenAIChatTutorProvider",
    "OpenAIResponsesTutorProvider",
    "REGULAR_PROVIDER_REQUEST_CONTRACT_VERSION",
    "TutorDecisionProvider",
    "TutorProviderError",
    "TutorProviderObservation",
    "TutorProviderRegistry",
    "provider_sdk_version",
]
