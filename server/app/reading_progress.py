"""Durable local reading attempts with idempotent outcomes and fenced ownership.

Call repository operations with asyncio.to_thread from async request/session code.
Parent-reported vocabulary is independent of these observed reading events.
"""

from __future__ import annotations

import hashlib
import secrets
import sqlite3
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal

from .database import get_db
from .stories import Story
from .word_bank import normalize_word_list

OutcomeKind = Literal["independent", "assisted", "manual", "incorrect", "unscorable", "help"]
ADVANCING_KINDS = {"independent", "assisted", "manual"}
LEASE_SECONDS = 15.0


class ProgressConflict(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def story_version(story: Story) -> str:
    return hashlib.sha256(story.content.encode("utf-8")).hexdigest()


def initialize_schema(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS reading_attempts (
            id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            story_id TEXT NOT NULL,
            story_version TEXT NOT NULL,
            story_title TEXT NOT NULL,
            story_content TEXT NOT NULL,
            word_count INTEGER NOT NULL CHECK(word_count > 0),
            current_index INTEGER NOT NULL DEFAULT 0 CHECK(current_index >= 0 AND current_index <= word_count),
            sequence INTEGER NOT NULL DEFAULT 0,
            owner_session_id TEXT,
            resume_token TEXT NOT NULL,
            lease_until REAL NOT NULL DEFAULT 0,
            started_at TEXT,
            completed_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(reading_attempts)")}
    if "start_request_id" not in columns:
        conn.execute("ALTER TABLE reading_attempts ADD COLUMN start_request_id TEXT")
    conn.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS reading_start_request
        ON reading_attempts(user_id, start_request_id) WHERE start_request_id IS NOT NULL
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS reading_attempts_learner_story
        ON reading_attempts(user_id, story_id, created_at DESC)
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS reading_outcomes (
            event_id TEXT PRIMARY KEY,
            attempt_id TEXT NOT NULL REFERENCES reading_attempts(id) ON DELETE CASCADE,
            sequence INTEGER NOT NULL,
            word_index INTEGER NOT NULL CHECK(word_index >= 0),
            word TEXT NOT NULL,
            kind TEXT NOT NULL CHECK(kind IN ('independent','assisted','manual','incorrect','unscorable','help')),
            attempts_count INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            UNIQUE(attempt_id, sequence)
        )
    """)
    conn.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS reading_one_advance_per_word
        ON reading_outcomes(attempt_id, word_index)
        WHERE kind IN ('independent','assisted','manual')
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS reading_outcomes_word
        ON reading_outcomes(attempt_id, word_index, kind)
    """)


@dataclass(frozen=True)
class ReadingCheckpoint:
    attempt_id: str
    story_id: str
    story_version: str
    word_count: int
    current_index: int
    sequence: int
    complete: bool
    started: bool
    saved_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ReadingLease:
    user_id: int
    owner_session_id: str
    resume_token: str
    checkpoint: ReadingCheckpoint
    word_attempts: dict[int, int] = field(default_factory=dict)


def _checkpoint(row: sqlite3.Row) -> ReadingCheckpoint:
    return ReadingCheckpoint(
        attempt_id=row["id"], story_id=row["story_id"], story_version=row["story_version"],
        word_count=row["word_count"], current_index=row["current_index"], sequence=row["sequence"],
        complete=row["completed_at"] is not None, started=row["started_at"] is not None,
        saved_at=row["updated_at"],
    )


def acquire_attempt(
    user_id: int,
    story: Story,
    owner_session_id: str,
    *,
    attempt_id: str | None = None,
    resume_token: str | None = None,
    reread: bool = False,
    take_over: bool = False,
    start_request_id: str | None = None,
) -> ReadingLease:
    """Resume the latest attempt; an explicit reread creates an independent attempt."""
    if not story.words:
        raise ValueError("Cannot read an empty story")
    with get_db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        latest = conn.execute(
            "SELECT * FROM reading_attempts WHERE user_id = ? AND story_id = ? ORDER BY rowid DESC LIMIT 1",
            (user_id, story.id),
        ).fetchone()
        replayed_start = False
        if start_request_id:
            original = conn.execute(
                "SELECT * FROM reading_attempts WHERE user_id = ? AND start_request_id = ?",
                (user_id, start_request_id),
            ).fetchone()
            if original:
                if original["story_id"] != story.id or latest is None or original["id"] != latest["id"]:
                    raise ProgressConflict("attempt_replaced")
                reread = False
                replayed_start = True
                attempt_id = original["id"]
        if attempt_id:
            requested = conn.execute(
                "SELECT * FROM reading_attempts WHERE id = ? AND user_id = ? AND story_id = ?",
                (attempt_id, user_id, story.id),
            ).fetchone()
            if requested is None:
                raise ProgressConflict("attempt_unavailable")
            if latest is None or requested["id"] != latest["id"]:
                raise ProgressConflict("attempt_replaced")
        if latest is not None:
            owns_resume = (
                attempt_id == latest["id"] and bool(resume_token)
                and secrets.compare_digest(resume_token or "", latest["resume_token"])
            )
            busy = bool(latest["owner_session_id"]) and latest["lease_until"] > time.time()
            if busy and not owns_resume and not take_over and not replayed_start:
                raise ProgressConflict("session_in_use")
            if latest["story_version"] != story_version(story) and not reread:
                raise ProgressConflict("story_changed")
            if reread:
                conn.execute(
                    "UPDATE reading_attempts SET owner_session_id = NULL, lease_until = 0 WHERE id = ?",
                    (latest["id"],),
                )
                latest = None
        # Keep a reconnect credential valid if its handshake acknowledgment is lost.
        # An explicit takeover revokes it; socket ownership still fences every write.
        new_token = latest["resume_token"] if latest is not None and not take_over else secrets.token_urlsafe(24)
        if latest is None:
            new_id, now = str(uuid.uuid4()), utc_now()
            conn.execute("""
                INSERT INTO reading_attempts (
                    id,user_id,story_id,story_version,story_title,story_content,word_count,
                    owner_session_id,resume_token,lease_until,created_at,updated_at,start_request_id
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (new_id, user_id, story.id, story_version(story), story.title, story.content,
                  len(story.words), owner_session_id, new_token, time.time() + LEASE_SECONDS, now, now, start_request_id))
        else:
            new_id = latest["id"]
            conn.execute(
                "UPDATE reading_attempts SET owner_session_id = ?, resume_token = ?, lease_until = ? WHERE id = ?",
                (owner_session_id, new_token, time.time() + LEASE_SECONDS, new_id),
            )
        row = conn.execute("SELECT * FROM reading_attempts WHERE id = ?", (new_id,)).fetchone()
        attempts = conn.execute("""
            SELECT word_index, MAX(attempts_count) AS count FROM reading_outcomes
            WHERE attempt_id = ? AND kind = 'incorrect' GROUP BY word_index
        """, (new_id,)).fetchall()
        return ReadingLease(user_id, owner_session_id, new_token, _checkpoint(row),
                            {item["word_index"]: item["count"] for item in attempts})


def _owned(conn: sqlite3.Connection, lease: ReadingLease) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM reading_attempts WHERE id = ? AND user_id = ?",
        (lease.checkpoint.attempt_id, lease.user_id),
    ).fetchone()
    if row is None or row["owner_session_id"] != lease.owner_session_id:
        raise ProgressConflict("attempt_replaced")
    if row["story_version"] != lease.checkpoint.story_version:
        raise ProgressConflict("story_changed")
    return row


def renew_attempt(lease: ReadingLease, *, started: bool = False) -> ReadingCheckpoint:
    with get_db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = _owned(conn, lease)
        conn.execute("""
            UPDATE reading_attempts SET lease_until = ?, started_at = COALESCE(started_at, ?)
            WHERE id = ?
        """, (time.time() + LEASE_SECONDS, utc_now() if started else None, row["id"]))
        return _checkpoint(conn.execute("SELECT * FROM reading_attempts WHERE id = ?", (row["id"],)).fetchone())


def release_attempt(lease: ReadingLease) -> None:
    with get_db() as conn:
        conn.execute("""
            UPDATE reading_attempts SET owner_session_id = NULL, lease_until = 0
            WHERE id = ? AND user_id = ? AND owner_session_id = ?
        """, (lease.checkpoint.attempt_id, lease.user_id, lease.owner_session_id))


def record_outcome(
    lease: ReadingLease,
    *,
    event_id: str,
    word_index: int,
    kind: OutcomeKind,
    attempts_count: int = 0,
) -> ReadingCheckpoint:
    """Commit one observed event; retries cannot double count a word or an event."""
    if type(word_index) is not int or type(attempts_count) is not int or attempts_count < 0:
        raise ValueError("Invalid word index or attempt count")
    if kind not in ADVANCING_KINDS | {"incorrect", "unscorable", "help"}:
        raise ValueError("Unknown reading outcome")
    with get_db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = _owned(conn, lease)
        existing = conn.execute("SELECT * FROM reading_outcomes WHERE event_id = ?", (event_id,)).fetchone()
        if existing:
            if (existing["attempt_id"] != row["id"] or existing["word_index"] != word_index
                    or existing["attempts_count"] != attempts_count):
                raise ProgressConflict("event_conflict")
            if existing["kind"] != kind and not (kind == "independent" and existing["kind"] == "assisted"):
                raise ProgressConflict("event_conflict")
            return _checkpoint(row)
        if word_index != row["current_index"] or row["completed_at"]:
            raise ProgressConflict("stale_position")
        if kind == "incorrect":
            previous = conn.execute("""
                SELECT MAX(attempts_count) FROM reading_outcomes
                WHERE attempt_id = ? AND word_index = ? AND kind = 'incorrect'
            """, (row["id"], word_index)).fetchone()[0]
            if previous is not None and attempts_count <= previous:
                return _checkpoint(row)
        if kind == "independent" and conn.execute("""
            SELECT 1 FROM reading_outcomes WHERE attempt_id = ? AND word_index = ? AND kind = 'help' LIMIT 1
        """, (row["id"], word_index)).fetchone():
            kind = "assisted"
        raw_word = row["story_content"].split()[word_index]
        normalized = normalize_word_list([raw_word])
        word = normalized[0] if normalized else raw_word.casefold()
        now, sequence = utc_now(), row["sequence"] + 1
        conn.execute("""
            INSERT INTO reading_outcomes(event_id,attempt_id,sequence,word_index,word,kind,attempts_count,created_at)
            VALUES (?,?,?,?,?,?,?,?)
        """, (event_id, row["id"], sequence, word_index, word, kind, attempts_count, now))
        index = word_index + 1 if kind in ADVANCING_KINDS else word_index
        complete = index == row["word_count"]
        conn.execute("""
            UPDATE reading_attempts SET current_index = ?, sequence = ?, completed_at = ?, updated_at = ?,
                started_at = COALESCE(started_at, ?), lease_until = ? WHERE id = ?
        """, (index, sequence, now if complete else None, now, now, time.time() + LEASE_SECONDS, row["id"]))
        if complete and row["story_id"].isdigit():
            conn.execute("UPDATE user_stories SET completed = 1 WHERE id = ? AND user_id = ?",
                         (int(row["story_id"]), lease.user_id))
        return _checkpoint(conn.execute("SELECT * FROM reading_attempts WHERE id = ?", (row["id"],)).fetchone())


def latest_checkpoint(user_id: int, story_id: str) -> ReadingCheckpoint | None:
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM reading_attempts WHERE user_id = ? AND story_id = ? ORDER BY rowid DESC LIMIT 1",
            (user_id, story_id),
        ).fetchone()
        return _checkpoint(row) if row else None


def reading_summary(user_id: int) -> dict[str, Any]:
    with get_db() as conn:
        attempts = conn.execute("""
            SELECT * FROM reading_attempts WHERE user_id = ? AND started_at IS NOT NULL ORDER BY rowid DESC
        """, (user_id,)).fetchall()
        counts = conn.execute("""
            SELECT o.kind, COUNT(*) AS count FROM reading_outcomes o
            JOIN reading_attempts a ON a.id = o.attempt_id WHERE a.user_id = ? GROUP BY o.kind
        """, (user_id,)).fetchall()
        latest: dict[str, dict[str, Any]] = {}
        for row in attempts:
            latest.setdefault(row["story_id"], {**_checkpoint(row).to_dict(), "title": row["story_title"]})
        return {
            "stories": list(latest.values()),
            "completed_attempts": sum(row["completed_at"] is not None for row in attempts),
            "outcomes": {row["kind"]: row["count"] for row in counts},
        }


def attempt_events(user_id: int, attempt_id: str) -> list[dict[str, Any]]:
    with get_db() as conn:
        rows = conn.execute("""
            SELECT o.* FROM reading_outcomes o JOIN reading_attempts a ON a.id = o.attempt_id
            WHERE a.user_id = ? AND a.id = ? ORDER BY o.sequence
        """, (user_id, attempt_id)).fetchall()
        return [dict(row) for row in rows]
