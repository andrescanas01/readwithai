"""Parent-maintained outside learning, separate from observed reading outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timezone
from typing import Any, Literal

from .database import get_db
from .word_bank import normalize_word_list

LearningContext = Literal["school", "home", "other", "unspecified"]
ParentWordStatus = Literal["known", "learning"]


def initialize_schema(conn: sqlite3.Connection) -> None:
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(known_words)")}
    for name, definition in {
        "learning_context": "TEXT NOT NULL DEFAULT 'unspecified' CHECK(learning_context IN ('school','home','other','unspecified'))",
        "learning_status": "TEXT NOT NULL DEFAULT 'known' CHECK(learning_status IN ('known','learning'))",
        "learned_on": "TEXT",
        "updated_at": "TEXT",
    }.items():
        if name not in columns:
            conn.execute(f"ALTER TABLE known_words ADD COLUMN {name} {definition}")


def add_parent_words(
    user_id: int, words: list[str], *, source: str,
    learning_context: LearningContext = "unspecified",
    learning_status: ParentWordStatus = "known", learned_on: date | None = None,
) -> int:
    """Import once. Existing reports are corrected explicitly, never silently downgraded."""
    now = datetime.now(timezone.utc).isoformat()
    with get_db() as conn:
        count = 0
        for word in normalize_word_list(words):
            cursor = conn.execute("""
                INSERT INTO known_words(user_id,word,source,learning_context,learning_status,learned_on,updated_at)
                VALUES (?,?,?,?,?,?,?) ON CONFLICT(user_id,word) DO NOTHING
            """, (user_id, word, source, learning_context, learning_status,
                  learned_on.isoformat() if learned_on else None, now))
            count += cursor.rowcount
        return count


def update_parent_word(
    user_id: int, word: str, *, learning_context: LearningContext,
    learning_status: ParentWordStatus, learned_on: date | None,
) -> bool:
    normalized = normalize_word_list([word])
    if len(normalized) != 1:
        return False
    with get_db() as conn:
        updated = conn.execute("""
            UPDATE known_words SET learning_context = ?, learning_status = ?, learned_on = ?, updated_at = ?
            WHERE user_id = ? AND word = ?
        """, (learning_context, learning_status, learned_on.isoformat() if learned_on else None,
              datetime.now(timezone.utc).isoformat(), user_id, normalized[0]))
        return updated.rowcount == 1


def word_library(user_id: int) -> dict[str, Any]:
    """One entry per word; 'familiar' is not a validated mastery or retention claim."""
    with get_db() as conn:
        # One read transaction prevents a summary mixing different database snapshots.
        conn.execute("BEGIN")
        reports = conn.execute("SELECT * FROM known_words WHERE user_id = ? ORDER BY word", (user_id,)).fetchall()
        observations = conn.execute("""
            SELECT o.word,o.kind,COUNT(*) AS count,MAX(o.created_at) AS latest
            FROM reading_outcomes o JOIN reading_attempts a ON a.id = o.attempt_id
            WHERE a.user_id = ? GROUP BY o.word,o.kind
        """, (user_id,)).fetchall()
        entries: dict[str, dict[str, Any]] = {}
        for report in reports:
            entries[report["word"]] = {
                "word": report["word"],
                "parent_report": {
                    "status": report["learning_status"], "context": report["learning_context"],
                    "entry_method": report["source"], "learned_on": report["learned_on"],
                    "reported_at": report["added_at"], "updated_at": report["updated_at"] or report["added_at"],
                },
                "app_observations": {},
                "last_observed_at": None,
            }
        for observation in observations:
            entry = entries.setdefault(observation["word"], {
                "word": observation["word"], "parent_report": None,
                "app_observations": {}, "last_observed_at": None,
            })
            entry["app_observations"][observation["kind"]] = observation["count"]
            entry["last_observed_at"] = max(entry["last_observed_at"] or "", observation["latest"])
        for entry in entries.values():
            report = entry["parent_report"]
            entry["familiar"] = bool((report and report["status"] == "known") or entry["app_observations"].get("independent", 0))
        ordered = [entries[word] for word in sorted(entries)]
        return {
            "entries": ordered,
            "familiar_count": sum(entry["familiar"] for entry in ordered),
            "parent_known_count": sum(bool(entry["parent_report"] and entry["parent_report"]["status"] == "known") for entry in ordered),
            "app_independent_word_count": sum(entry["app_observations"].get("independent", 0) > 0 for entry in ordered),
        }


def familiar_words(user_id: int) -> list[str]:
    return [entry["word"] for entry in word_library(user_id)["entries"] if entry["familiar"]]
