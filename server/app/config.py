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
    supabase_url: Optional[str] = None
    supabase_anon_key: Optional[str] = None
    supabase_service_role_key: Optional[str] = None
    tutor_model: str = "gpt-4o-mini"
    transcription_model: str = "gpt-4o-mini-transcribe"
    app_environment: str = "development"

    @property
    def supabase_enabled(self) -> bool:
        return bool(self.supabase_url and (self.supabase_service_role_key or self.supabase_anon_key))


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Load settings from environment variables once per process."""

    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY must be set")

    return Settings(
        openai_api_key=api_key,
        supabase_url=os.getenv("SUPABASE_URL"),
        supabase_anon_key=os.getenv("SUPABASE_ANON_KEY"),
        supabase_service_role_key=os.getenv("SUPABASE_SERVICE_ROLE_KEY"),
        tutor_model=os.getenv("TUTOR_MODEL", "gpt-5-mini"),
        transcription_model=os.getenv("TRANSCRIPTION_MODEL", "gpt-4o-mini-transcribe"),
        app_environment=os.getenv("APP_ENV", "development"),
    )


__all__ = ["Settings", "get_settings"]
