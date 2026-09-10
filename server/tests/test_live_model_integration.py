"""Explicitly opt-in synthetic smoke tests for current external model contracts."""

from __future__ import annotations

import asyncio
import os

import pytest

from app.config import get_settings
from app.model_routing import RealtimeVariant, TutorModelRoute, privacy_preserving_id
from app.realtime.base import TutoringContext
from app.realtime.openai_provider import OpenAIRealtimeTutorProvider
from app.tutor_decision import (
    TutorDecisionRequest,
    TutorToolName,
    validate_tutor_decision,
)
from app.tutor_providers import TutorProviderRegistry
from app.tutor_tools import build_tutor_decision_tool_catalog


@pytest.mark.model_integration
@pytest.mark.asyncio
@pytest.mark.skipif(
    os.getenv("RUN_MODEL_INTEGRATION") != "1",
    reason="set RUN_MODEL_INTEGRATION=1 to acknowledge external synthetic model calls",
)
async def test_gemini_live_valid_and_forced_decisions() -> None:
    settings = get_settings()
    if not settings.gemini_api_key:
        pytest.skip("GEMINI_API_KEY is not configured")
    registry = TutorProviderRegistry(settings)
    route = TutorModelRoute(
        provider="gemini_interactions",
        model="gemini-3.7-flash",
        reasoning_or_thinking_level="medium",
    )
    provider = registry.get(route.provider)
    base = {
        "system_prompt": (
            "You are a brief reading tutor. Return the required structured decision. "
            "Use only the exact canonical tool catalog below; never invent argument values.\n"
            f"{build_tutor_decision_tool_catalog()}"
        ),
        "user_prompt": "Synthetic fixture: help decode ship without revealing the answer.",
        "target_word": "ship",
    }
    try:
        unforced_request = TutorDecisionRequest(**base)
        unforced = await provider.decide(unforced_request, route)
        validate_tutor_decision(unforced, unforced_request)

        forced_request = TutorDecisionRequest(
            **base,
            forced_tool=TutorToolName.CUE_VISUAL_ATTENTION,
        )
        forced = await provider.decide(forced_request, route)
        assert (
            validate_tutor_decision(forced, forced_request).tool
            == forced_request.forced_tool
        )
    finally:
        await registry.aclose()


@pytest.mark.model_integration
@pytest.mark.asyncio
@pytest.mark.skipif(
    os.getenv("RUN_MODEL_INTEGRATION") != "1",
    reason="set RUN_MODEL_INTEGRATION=1 to acknowledge external synthetic model calls",
)
async def test_luna_live_forced_decision() -> None:
    """Protect the exact current Responses request shape against API drift."""

    settings = get_settings()
    if not settings.openai_api_key:
        pytest.skip("OPENAI_API_KEY is not configured")
    registry = TutorProviderRegistry(settings)
    route = TutorModelRoute(
        provider="openai_responses",
        model="gpt-5.6-luna",
        reasoning_or_thinking_level="low",
    )
    provider = registry.get(route.provider)
    request = TutorDecisionRequest(
        system_prompt=(
            "You are a brief reading tutor. Return the required structured decision. "
            "The say field must contain one short, non-empty encouragement. "
            "Use only the exact canonical tool catalog below; never invent argument values.\n"
            f"{build_tutor_decision_tool_catalog()}"
        ),
        user_prompt=(
            "Synthetic fixture: briefly encourage the reader and help decode ship "
            "without revealing the answer."
        ),
        target_word="ship",
        forced_tool=TutorToolName.CUE_VISUAL_ATTENTION,
        safety_identifier=privacy_preserving_id(
            "synthetic-luna-smoke",
            "synthetic-live-smoke-secret",
            namespace="openai_safety_identifier",
        ),
    )
    try:
        decision = await provider.decide(request, route)
        assert validate_tutor_decision(decision, request).tool == request.forced_tool
    finally:
        await registry.aclose()


@pytest.mark.realtime_integration
@pytest.mark.asyncio
@pytest.mark.skipif(
    os.getenv("RUN_REALTIME_INTEGRATION") != "1",
    reason="set RUN_REALTIME_INTEGRATION=1 to acknowledge an external Realtime call",
)
async def test_openai_realtime_live_configures_and_closes_once() -> None:
    settings = get_settings()
    variant = RealtimeVariant(
        model="gpt-realtime-2.1",
        reasoning_effort="low",
        voice="coral",
        prompt_version="realtime_prompt_v1_ga",
        protocol_version="openai_realtime_ga_2026_05",
        experiment_arm="synthetic_live_smoke",
    )
    provider = OpenAIRealtimeTutorProvider(
        settings,
        variant,
        privacy_preserving_id(
            "synthetic-live-smoke",
            settings.safety_identifier_hmac_secret,
            namespace="openai_safety_identifier",
        ),
    )
    audio_done = asyncio.Event()
    ended: list[tuple[bool, str, str]] = []
    started = await provider.start_session(
        TutoringContext(
            word="ship",
            word_index=0,
            attempts=2,
            story_title="Synthetic smoke",
            story_context="Synthetic text with no personal data.",
        ),
        lambda audio: None,
        audio_done.set,
        lambda text, final: None,
        lambda name, arguments: None,
        lambda success, reason, source: ended.append((success, reason, source)),
    )
    try:
        assert started is True
        await asyncio.wait_for(audio_done.wait(), timeout=15)
    finally:
        await provider.end_session(reason="synthetic_smoke_complete")
    assert len(ended) == 1
