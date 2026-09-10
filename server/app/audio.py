"""Text-to-Speech (TTS) utilities for the tutor.

We keep TTS server-side to avoid exposing API keys to the client. The client receives
base64-encoded audio bytes over the existing WebSocket channel.

Design note:
- For "karaoke" sync, we prefer *chained audio*: generate multiple short clips (e.g.,
  per grapheme/phoneme segment) and drive UI highlighting from clip boundaries.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import logging
from collections import OrderedDict
from dataclasses import dataclass
from typing import Optional

import httpx

from .logging_utils import log_sanitized_exception

logger = logging.getLogger(__name__)


def _cache_key(*, model: str, voice: str, response_format: str, speed: float, text: str) -> str:
    # Hash for bounded key size (text can be large).
    raw = f"{model}|{voice}|{response_format}|{speed:.2f}|{text}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


@dataclass
class AudioService:
    """Small async TTS client with an in-memory LRU cache."""

    api_key: str
    model: str = "tts-1"
    voice: str = "alloy"
    response_format: str = "mp3"
    speed: float = 1.0
    timeout_seconds: float = 20.0
    max_cache_entries: int = 256

    def __post_init__(self) -> None:
        self._cache: "OrderedDict[str, str]" = OrderedDict()
        self._lock = asyncio.Lock()

    async def speak_base64(self, text: str, *, speed: Optional[float] = None) -> str:
        """Generate audio for text and return base64-encoded bytes.

        Returns empty string if text is empty, or if generation fails.
        """
        clean = (text or "").strip()
        if not clean:
            return ""

        eff_speed = self.speed if speed is None else float(speed)
        key = _cache_key(
            model=self.model,
            voice=self.voice,
            response_format=self.response_format,
            speed=eff_speed,
            text=clean,
        )

        async with self._lock:
            cached = self._cache.get(key)
            if cached is not None:
                self._cache.move_to_end(key)
                return cached

        audio_bytes = await self._call_openai_tts(clean, speed=eff_speed)
        if not audio_bytes:
            return ""

        b64 = base64.b64encode(audio_bytes).decode("ascii")

        async with self._lock:
            self._cache[key] = b64
            self._cache.move_to_end(key)
            while len(self._cache) > self.max_cache_entries:
                self._cache.popitem(last=False)

        return b64

    async def _call_openai_tts(self, text: str, *, speed: float) -> bytes:
        """Call OpenAI /v1/audio/speech and return raw audio bytes.

        We use httpx directly to avoid coupling to a specific OpenAI SDK response type.
        """
        url = "https://api.openai.com/v1/audio/speech"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "voice": self.voice,
            "input": text,
            "response_format": self.response_format,
            "speed": speed,
        }

        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                resp = await client.post(url, headers=headers, json=payload)
                resp.raise_for_status()
                return resp.content
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log_sanitized_exception(
                logger,
                "TTS generation failed",
                e,
                level=logging.WARNING,
            )
            return b""


__all__ = ["AudioService"]
