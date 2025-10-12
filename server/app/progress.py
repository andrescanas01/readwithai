"""Supabase persistence for learner progress."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any, Dict, Optional

from supabase import Client, create_client

from .config import Settings


@dataclass
class ProgressRecord:
    user_id: str
    story_id: str
    word_index: int
    attempts: int
    successes: int
    last_updated: dt.datetime


class ProgressRepository:
    """Encapsulates Supabase access for storing learner progress."""

    def __init__(self, settings: Settings):
        self._settings = settings
        self._client: Optional[Client] = None
        if settings.supabase_enabled:
            self._client = create_client(
                settings.supabase_url, settings.supabase_service_role_key or settings.supabase_anon_key
            )

    @property
    def enabled(self) -> bool:
        return self._client is not None

    async def record_attempt(
        self,
        *,
        user_id: str,
        story_id: str,
        word_index: int,
        correct: bool,
    ) -> None:
        """Upsert learner progress for a specific story."""

        if not self._client:
            return

        response = self._client.table("progress").select("*").match(
            {"user_id": user_id, "story_id": story_id}
        ).execute()
        existing: Optional[Dict[str, Any]] = response.data[0] if response.data else None

        attempts = (existing["attempts"] if existing else 0) + 1
        successes = (existing["successes"] if existing else 0) + (1 if correct else 0)
        payload = {
            "user_id": user_id,
            "story_id": story_id,
            "word_index": word_index,
            "attempts": attempts,
            "successes": successes,
            "last_updated": dt.datetime.utcnow().isoformat(),
        }
        self._client.table("progress").upsert(payload).execute()

    async def get_progress(self, *, user_id: str, story_id: str) -> Optional[ProgressRecord]:
        if not self._client:
            return None

        response = self._client.table("progress").select("*").match(
            {"user_id": user_id, "story_id": story_id}
        ).execute()
        if not response.data:
            return None

        item = response.data[0]
        return ProgressRecord(
            user_id=item["user_id"],
            story_id=item["story_id"],
            word_index=item["word_index"],
            attempts=item.get("attempts", 0),
            successes=item.get("successes", 0),
            last_updated=dt.datetime.fromisoformat(item["last_updated"]),
        )


__all__ = ["ProgressRepository", "ProgressRecord"]
