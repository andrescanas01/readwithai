"""Conservative practice evidence shared by parent summaries and offline reports.

These labels describe recorded observations, not acoustic validity or learning
efficacy. Callers provide one SQLite read transaction for a consistent snapshot.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from datetime import datetime, timedelta
from typing import Any

EVIDENCE_VERSION = "practice-evidence-v2"
REVIEW_WINDOWS = {"day1": (24, 48), "day7": (168, 192)}


def first_started_attempt(
    conn: sqlite3.Connection,
    user_id: int,
    story_id: int | str,
) -> sqlite3.Row | None:
    return conn.execute(
        """SELECT * FROM reading_attempts WHERE user_id=? AND story_id=?
        AND started_at IS NOT NULL ORDER BY rowid LIMIT 1""",
        (user_id, str(story_id)),
    ).fetchone()


def retry_anchor(conn: sqlite3.Connection, user_id: int, word: str) -> str | None:
    return conn.execute(
        """SELECT MIN(a.completed_at) FROM reading_practice_words w
        JOIN reading_practice_rounds r ON r.id=w.round_id
        JOIN reading_attempts a ON a.user_id=r.user_id AND a.story_id=CAST(r.story_id AS TEXT)
        WHERE w.user_id=? AND w.word=? AND w.stage='retry'""",
        (user_id, word),
    ).fetchone()[0]


def word_evidence(
    conn: sqlite3.Connection,
    *,
    user_id: int,
    word: str,
    stage: str,
    attempt: sqlite3.Row | None,
) -> dict[str, Any]:
    """Keep timing and exclusion facts even when an observation cannot qualify."""
    if stage not in {"retry", "day1", "day7", "transfer"}:
        raise ValueError("Unknown practice evidence stage")
    if attempt is not None and attempt["user_id"] != user_id:
        raise KeyError("Reading attempt not found")
    anchor = retry_anchor(conn, user_id, word)
    events = conn.execute(
        "SELECT kind,created_at FROM reading_outcomes WHERE attempt_id=? AND word=? ORDER BY sequence",
        (attempt["id"] if attempt else None, word),
    ).fetchall()
    counts = dict(Counter(row["kind"] for row in events))
    parent = conn.execute(
        "SELECT caregiver_support FROM reading_parent_observations WHERE attempt_id=?",
        (attempt["id"] if attempt else None,),
    ).fetchone()
    support = parent[0] if parent else None
    first = (
        first_started_attempt(conn, user_id, attempt["story_id"]) if attempt else None
    )
    is_first = bool(first and attempt and first["id"] == attempt["id"])
    started_at = attempt["started_at"] if attempt else None
    completed = bool(attempt and attempt["completed_at"])

    def hours(timestamp: str | None) -> float | None:
        if not timestamp or not anchor:
            return None
        return (
            datetime.fromisoformat(timestamp) - datetime.fromisoformat(anchor)
        ).total_seconds() / 3600

    started_hours = hours(started_at)
    first_hours = hours(events[0]["created_at"]) if events else None
    last_hours = hours(events[-1]["created_at"]) if events else None
    window = REVIEW_WINDOWS.get(stage)
    in_window = (
        all(
            value is not None and window[0] <= value < window[1]
            for value in (started_hours, first_hours, last_hours)
        )
        if window and events
        else None
    )
    recent_help = False
    if events and attempt:
        first_time = datetime.fromisoformat(events[0]["created_at"])
        recent_help = bool(
            conn.execute(
                """SELECT 1 FROM reading_outcomes o JOIN reading_attempts a ON a.id=o.attempt_id
            WHERE a.user_id=? AND o.word=? AND o.attempt_id!=? AND o.kind IN ('help','assisted')
            AND o.created_at>=? AND o.created_at<=? LIMIT 1""",
                (
                    user_id,
                    word,
                    attempt["id"],
                    (first_time - timedelta(seconds=30)).isoformat(),
                    events[-1]["created_at"],
                ),
            ).fetchone()
        )
    exclusions = []
    if stage == "retry":
        exclusions.append("immediate_retry")
    if not started_at:
        exclusions.append("not_started")
    elif not is_first:
        exclusions.append("not_first_attempt")
    if not completed:
        exclusions.append("incomplete")
    if not anchor:
        exclusions.append("no_retry_anchor")
    if support != "none":
        exclusions.append(
            "caregiver_help" if support == "helped" else "caregiver_support_unknown"
        )
    if not events:
        exclusions.append("no_word_observation")
    exclusions.extend(
        f"observed_{kind}" for kind in sorted(counts) if kind != "independent"
    )
    if window and in_window is False:
        exclusions.append("outside_window")
    if recent_help:
        exclusions.append("recent_model_or_help")
    return {
        "word": word,
        "stage": stage,
        "first_attempt": is_first,
        "complete": completed,
        "caregiver_support": support,
        "outcomes": counts,
        "started_elapsed_hours": round(started_hours, 3)
        if started_hours is not None
        else None,
        "elapsed_hours": round(first_hours, 3) if first_hours is not None else None,
        "last_elapsed_hours": round(last_hours, 3) if last_hours is not None else None,
        "in_window": in_window,
        "qualified": not exclusions,
        "exclusions": exclusions,
    }
