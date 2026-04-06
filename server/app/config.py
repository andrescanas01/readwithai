"""Configuration utilities for the reading tutor backend."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from typing import Optional

from dotenv import load_dotenv

# Load .env file from the server directory
load_dotenv()


@dataclass(frozen=True)
class Settings:
    """Runtime configuration loaded from environment variables."""

    openai_api_key: str
    gemini_api_key: Optional[str] = None
    supabase_url: Optional[str] = None
    supabase_anon_key: Optional[str] = None
    supabase_service_role_key: Optional[str] = None
    # OpenAI model used only for the tutor fallback (tool-calling) and other OpenAI chat usage.
    openai_tutor_model: str = "gpt-4o-mini"
    # Gemini model used for tutor argument generation when GEMINI_API_KEY is set.
    gemini_tutor_model: str = "gemini-3-flash-preview"
    transcription_model: str = "gpt-4o-mini-transcribe"
    app_environment: str = "development"
    # FFmpeg audio enhancement for better ASR accuracy (requires ffmpeg installed)
    enable_audio_enhancement: bool = False
    # Azure Speech Services for phoneme-level pronunciation assessment
    azure_speech_key: Optional[str] = None
    azure_speech_region: str = "eastus"
    azure_pronunciation_enabled: bool = False
    azure_timeout_seconds: float = 2.0

    # Realtime API Tutoring Mode (experimental, isolated feature)
    # When enabled, struggles trigger realtime API for natural conversation
    enable_realtime_tutoring: bool = False
    realtime_max_duration_seconds: float = 45.0
    realtime_max_turns: int = 5


    # Realtime mode behavior - control parallel ASR/Azure during realtime sessions
    # When False (default), local ASR continues during realtime tutoring to detect correct words
    # This allows ASR to interrupt the tutor when the child says the word correctly
    realtime_disable_local_asr: bool = False
    # When True, Azure pronunciation assessment is paused during realtime tutoring
    realtime_disable_azure: bool = True

    # Client-side Realtime mode (OpenAI Agents SDK with WebRTC)
    # When True, struggling readers connect directly to OpenAI via WebRTC in the browser
    # When False, audio is routed through our backend WebSocket (server-side realtime)
    realtime_client_side: bool = True  # Default to client-side for better latency

    # Graphiti Memory System (personalized learning memory)
    # When enabled, tracks phoneme struggles, reading rules, and learning progress
    # across sessions using a Neo4j knowledge graph
    memory_enabled: bool = False
    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: str = "readwithai_dev"

    @property
    def supabase_enabled(self) -> bool:
        return bool(self.supabase_url and (self.supabase_service_role_key or self.supabase_anon_key))

    @property
    def azure_enabled(self) -> bool:
        """Returns True if Azure Pronunciation Assessment is configured and enabled."""
        return bool(self.azure_speech_key and self.azure_pronunciation_enabled)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Load settings from environment variables once per process."""

    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY must be set")

    gemini_key = os.getenv("GEMINI_API_KEY")

    # Back-compat: historically we used TUTOR_MODEL for OpenAI. Now we support:
    # - OPENAI_TUTOR_MODEL (preferred) / TUTOR_MODEL (fallback)
    # - GEMINI_TUTOR_MODEL (preferred)
    tutor_model_env = os.getenv("TUTOR_MODEL")
    openai_tutor_model = os.getenv("OPENAI_TUTOR_MODEL")
    gemini_tutor_model = os.getenv("GEMINI_TUTOR_MODEL")

    if tutor_model_env:
        if tutor_model_env.startswith("gemini-") and not gemini_tutor_model:
            gemini_tutor_model = tutor_model_env
        elif not openai_tutor_model:
            openai_tutor_model = tutor_model_env

    if not openai_tutor_model:
        openai_tutor_model = "gpt-4o-mini"
    if not gemini_tutor_model:
        gemini_tutor_model = "gemini-3-flash-preview"

    # Audio enhancement flag (default: false)
    enable_audio_enhancement = os.getenv("ENABLE_AUDIO_ENHANCEMENT", "").lower() in ("true", "1", "yes")

    # Azure Pronunciation Assessment settings
    azure_pronunciation_enabled = os.getenv("AZURE_PRONUNCIATION_ENABLED", "").lower() in ("true", "1", "yes")
    azure_timeout_str = os.getenv("AZURE_TIMEOUT_SECONDS", "2.0")
    try:
        azure_timeout_seconds = float(azure_timeout_str)
    except ValueError:
        azure_timeout_seconds = 2.0

    # Realtime API Tutoring Mode (experimental)
    enable_realtime_tutoring = os.getenv("ENABLE_REALTIME_TUTORING", "").lower() in ("true", "1", "yes")
    realtime_max_duration_str = os.getenv("REALTIME_MAX_DURATION_SECONDS", "45.0")
    realtime_max_turns_str = os.getenv("REALTIME_MAX_TURNS", "5")
    try:
        realtime_max_duration_seconds = float(realtime_max_duration_str)
    except ValueError:
        realtime_max_duration_seconds = 45.0
    try:
        realtime_max_turns = int(realtime_max_turns_str)
    except ValueError:
        realtime_max_turns = 5


    # Realtime mode behavior - ASR continues by default to detect correct words
    realtime_disable_local_asr = os.getenv("REALTIME_DISABLE_LOCAL_ASR", "false").lower() in ("true", "1", "yes")
    realtime_disable_azure = os.getenv("REALTIME_DISABLE_AZURE", "true").lower() in ("true", "1", "yes")

    # Client-side vs server-side realtime mode
    # When True, browser connects directly to OpenAI via WebRTC (lower latency)
    # When False, audio routes through our backend WebSocket (server-side processing)
    realtime_client_side = os.getenv("REALTIME_CLIENT_SIDE", "true").lower() in ("true", "1", "yes")

    # Graphiti Memory System settings
    memory_enabled = os.getenv("MEMORY_ENABLED", "").lower() in ("true", "1", "yes")
    neo4j_uri = os.getenv("NEO4J_URI", "bolt://localhost:7687")
    neo4j_user = os.getenv("NEO4J_USER", "neo4j")
    neo4j_password = os.getenv("NEO4J_PASSWORD", "readwithai_dev")

    return Settings(
        openai_api_key=api_key,
        gemini_api_key=gemini_key,
        supabase_url=os.getenv("SUPABASE_URL"),
        supabase_anon_key=os.getenv("SUPABASE_ANON_KEY"),
        supabase_service_role_key=os.getenv("SUPABASE_SERVICE_ROLE_KEY"),
        openai_tutor_model=openai_tutor_model,
        gemini_tutor_model=gemini_tutor_model,
        transcription_model=os.getenv("TRANSCRIPTION_MODEL", "gpt-4o-mini-transcribe"),
        app_environment=os.getenv("APP_ENV", "development"),
        enable_audio_enhancement=enable_audio_enhancement,
        azure_speech_key=os.getenv("AZURE_SPEECH_KEY"),
        azure_speech_region=os.getenv("AZURE_SPEECH_REGION", "eastus"),
        azure_pronunciation_enabled=azure_pronunciation_enabled,
        azure_timeout_seconds=azure_timeout_seconds,
        enable_realtime_tutoring=enable_realtime_tutoring,
        realtime_max_duration_seconds=realtime_max_duration_seconds,
        realtime_max_turns=realtime_max_turns,
        realtime_disable_local_asr=realtime_disable_local_asr,
        realtime_disable_azure=realtime_disable_azure,
        realtime_client_side=realtime_client_side,
        memory_enabled=memory_enabled,
        neo4j_uri=neo4j_uri,
        neo4j_user=neo4j_user,
        neo4j_password=neo4j_password,
    )


__all__ = ["Settings", "get_settings"]
