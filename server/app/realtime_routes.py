"""Authenticated client-secret routes for browser-side OpenAI Realtime."""

from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict, deque
from datetime import date
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field

from . import auth as auth_module
from . import models
from .config import get_settings
from .logging_utils import log_sanitized_exception
from .model_telemetry import age_band, telemetry_word_type
from .model_routing import (
    is_realtime_rollout_eligible,
    privacy_preserving_id,
    resolve_realtime_variant,
)
from .realtime.base import TutoringContext
from .realtime.protocol import build_realtime_session_config

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/realtime", tags=["realtime"])


class RealtimeSessionRequest(BaseModel):
    """Bounded tutoring context used to mint one short-lived client secret."""

    word: str = Field(min_length=1, max_length=80)
    word_index: int = Field(ge=0)
    attempts: int = Field(ge=0, le=100)
    weak_phonemes: list[str] | None = Field(default=None, max_length=40)
    phoneme_history_summary: str | None = Field(default=None, max_length=2_000)
    tools_already_tried: list[str] | None = Field(default=None, max_length=30)
    story_title: str = Field(default="", max_length=300)
    story_context: str = Field(default="", max_length=8_000)


class RealtimeSessionResponse(BaseModel):
    """Ephemeral credential plus the immutable model/session contract."""

    client_secret: str
    session_id: str
    expires_at: int
    model: str
    protocol_version: str
    prompt_version: str
    rollout_id: str
    rollout_stage: str
    experiment_id: str
    experiment_stage: str
    experiment_arm: str
    instructions: str
    tools: list[dict[str, Any]]
    voice: str
    session_config: dict[str, Any]


class _PerUserRateLimiter:
    """Small process-local sliding-window limiter for credential minting."""

    def __init__(self, window_seconds: float = 60.0) -> None:
        self._window_seconds = window_seconds
        self._requests: dict[int, deque[float]] = defaultdict(deque)
        self._lock = asyncio.Lock()

    async def allow(self, user_id: int, limit: int) -> bool:
        now = time.monotonic()
        cutoff = now - self._window_seconds
        async with self._lock:
            history = self._requests[user_id]
            while history and history[0] <= cutoff:
                history.popleft()
            if len(history) >= limit:
                return False
            history.append(now)
            return True

    async def reset(self) -> None:
        """Clear state for isolated tests."""

        async with self._lock:
            self._requests.clear()


_client_secret_limiter = _PerUserRateLimiter()


def _get_authenticated_user(
    authorization: Annotated[str | None, Header()] = None,
) -> models.User:
    if not authorization:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authorization header required")

    scheme, separator, credentials = authorization.partition(" ")
    token = credentials if separator and scheme.lower() == "bearer" else authorization
    user = auth_module.get_current_user(token.strip())
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")
    return user


def _profile_age_band(user_id: int) -> str:
    try:
        profile = models.get_user_profile(user_id)
        if not profile or not profile.birthday:
            return "unknown"
        today = date.today()
        age = today.year - profile.birthday.year - (
            (today.month, today.day)
            < (profile.birthday.month, profile.birthday.day)
        )
        return age_band(age)
    except Exception as exc:
        log_sanitized_exception(logger, "Realtime profile age lookup failed", exc)
        return "unknown"


def _build_context(request: RealtimeSessionRequest, *, user_id: int) -> TutoringContext:
    phoneme_summary = request.phoneme_history_summary
    if request.weak_phonemes:
        current = ", ".join(item[:40] for item in request.weak_phonemes)
        phoneme_summary = f"Current weak phonemes: {current}. {phoneme_summary or ''}".strip()
    return TutoringContext(
        word=request.word.strip(),
        word_index=request.word_index,
        attempts=request.attempts,
        azure_insights=None,
        phoneme_history_summary=phoneme_summary,
        tools_already_tried=request.tools_already_tried or [],
        story_title=request.story_title,
        story_context=request.story_context,
        age_band=_profile_age_band(user_id),
        word_type=telemetry_word_type(request.word),
    )


@router.post("/session", response_model=RealtimeSessionResponse)
async def create_realtime_session(
    request: RealtimeSessionRequest,
    user: Annotated[models.User, Depends(_get_authenticated_user)],
) -> RealtimeSessionResponse:
    """Mint a GA client secret without exposing the standard API key."""

    settings = get_settings()
    if not settings.enable_realtime_tutoring:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Realtime tutoring is not enabled")
    if not settings.realtime_client_side:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Client-side realtime is not enabled")
    stable_subject = str(user.id)
    if not is_realtime_rollout_eligible(settings, stable_subject):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Realtime tutoring is not enabled for this account",
        )
    if not await _client_secret_limiter.allow(user.id, settings.realtime_client_secret_rate_limit):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Realtime session rate limit exceeded")

    context = _build_context(request, user_id=user.id)
    variant = resolve_realtime_variant(settings, stable_subject)
    safety_identifier = privacy_preserving_id(
        stable_subject,
        settings.safety_identifier_hmac_secret,
        namespace="openai_safety_identifier",
    )
    session_config = build_realtime_session_config(
        context=context,
        settings=settings,
        variant=variant,
        create_response=True,
    )
    headers = {
        "Authorization": f"Bearer {settings.openai_api_key}",
        "Content-Type": "application/json",
    }
    if safety_identifier:
        headers["OpenAI-Safety-Identifier"] = safety_identifier

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(10.0)) as client:
            response = await client.post(
                "https://api.openai.com/v1/realtime/client_secrets",
                headers=headers,
                json={
                    "expires_after": {
                        "anchor": "created_at",
                        "seconds": settings.realtime_client_secret_ttl_seconds,
                    },
                    "session": session_config,
                },
            )
        response.raise_for_status()
        payload = response.json()
        secret = payload.get("value")
        expires_at = payload.get("expires_at")
        remote_session = payload.get("session")
        session_id = remote_session.get("id") if isinstance(remote_session, dict) else None
        if not isinstance(secret, str) or not secret or not isinstance(expires_at, int):
            raise ValueError("OpenAI returned an incomplete client-secret response")
        if not isinstance(session_id, str):
            session_id = ""
    except httpx.TimeoutException as exc:
        log_sanitized_exception(logger, "Realtime client-secret request timed out", exc)
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail="Realtime provider timed out") from exc
    except (httpx.HTTPStatusError, httpx.RequestError, ValueError, TypeError) as exc:
        log_sanitized_exception(logger, "Realtime client-secret request failed", exc)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Realtime provider unavailable") from exc

    logger.info(
        "Minted Realtime client secret model=%s arm=%s experiment_stage=%s "
        "expires_at=%s",
        variant.model,
        variant.experiment_arm,
        variant.experiment_stage,
        expires_at,
    )
    return RealtimeSessionResponse(
        client_secret=secret,
        session_id=session_id,
        expires_at=expires_at,
        model=variant.model,
        protocol_version=variant.protocol_version,
        prompt_version=variant.prompt_version,
        rollout_id=variant.rollout_id,
        rollout_stage=variant.rollout_stage,
        experiment_id=variant.experiment_id,
        experiment_stage=variant.experiment_stage,
        experiment_arm=variant.experiment_arm,
        instructions=session_config["instructions"],
        tools=session_config["tools"],
        voice=variant.voice,
        session_config=session_config,
    )


@router.get("/config")
async def get_realtime_config() -> dict[str, Any]:
    settings = get_settings()
    return {
        "enabled": settings.enable_realtime_tutoring,
        "client_side": settings.realtime_client_side,
        "rollout_stage": settings.realtime_rollout_stage,
        "experiment_stage": settings.realtime_experiment_stage,
        "max_duration_seconds": settings.realtime_max_duration_seconds,
        "max_turns": settings.realtime_max_turns,
        "protocol_version": settings.realtime_protocol_version,
    }


__all__ = ["router"]
