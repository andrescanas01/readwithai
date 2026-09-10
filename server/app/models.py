"""Database models and data access functions for ReadWithAI."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime
from typing import List, Optional

from .database import get_db


@dataclass
class User:
    """User account model."""

    id: int
    username: str
    password_hash: str
    created_at: datetime

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> User:
        return cls(
            id=row["id"],
            username=row["username"],
            password_hash=row["password_hash"],
            created_at=datetime.fromisoformat(row["created_at"]) if row["created_at"] else datetime.now(),
        )


@dataclass
class UserProfile:
    """User profile with onboarding data."""

    id: int
    user_id: int
    birthday: Optional[date]
    gender: Optional[str]
    onboarding_completed: bool
    created_at: datetime

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> UserProfile:
        birthday = None
        if row["birthday"]:
            birthday = date.fromisoformat(row["birthday"])
        return cls(
            id=row["id"],
            user_id=row["user_id"],
            birthday=birthday,
            gender=row["gender"],
            onboarding_completed=bool(row["onboarding_completed"]),
            created_at=datetime.fromisoformat(row["created_at"]) if row["created_at"] else datetime.now(),
        )


@dataclass
class KnownWord:
    """A word the user knows."""

    id: int
    user_id: int
    word: str
    added_at: datetime
    source: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> KnownWord:
        return cls(
            id=row["id"],
            user_id=row["user_id"],
            word=row["word"],
            added_at=datetime.fromisoformat(row["added_at"]) if row["added_at"] else datetime.now(),
            source=row["source"] or "onboarding",
        )


@dataclass
class UserStory:
    """A story generated for a user."""

    id: int
    user_id: int
    title: str
    content: str
    new_words: List[str]
    completed: bool
    created_at: datetime

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> UserStory:
        new_words = []
        if row["new_words"]:
            try:
                new_words = json.loads(row["new_words"])
            except json.JSONDecodeError:
                new_words = row["new_words"].split(",") if row["new_words"] else []
        return cls(
            id=row["id"],
            user_id=row["user_id"],
            title=row["title"],
            content=row["content"],
            new_words=new_words,
            completed=bool(row["completed"]),
            created_at=datetime.fromisoformat(row["created_at"]) if row["created_at"] else datetime.now(),
        )


# ===========================================================================
# User CRUD Operations
# ===========================================================================


def create_user(username: str, password_hash: str) -> Optional[User]:
    """Create a new user. Returns None if username already exists."""
    with get_db() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute(
                "INSERT INTO users (username, password_hash) VALUES (?, ?)",
                (username, password_hash),
            )
            user_id = cursor.lastrowid
            # Also create an empty profile
            cursor.execute(
                "INSERT INTO user_profiles (user_id) VALUES (?)",
                (user_id,),
            )
            conn.commit()
            return get_user_by_id(user_id)
        except sqlite3.IntegrityError:
            return None


def get_user_by_id(user_id: int) -> Optional[User]:
    """Get a user by ID."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM users WHERE id = ?", (user_id,))
        row = cursor.fetchone()
        return User.from_row(row) if row else None


def get_user_by_username(username: str) -> Optional[User]:
    """Get a user by username."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM users WHERE username = ?", (username,))
        row = cursor.fetchone()
        return User.from_row(row) if row else None


# ===========================================================================
# User Profile CRUD Operations
# ===========================================================================


def get_user_profile(user_id: int) -> Optional[UserProfile]:
    """Get user profile by user ID."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM user_profiles WHERE user_id = ?", (user_id,))
        row = cursor.fetchone()
        return UserProfile.from_row(row) if row else None


def update_user_profile(
    user_id: int,
    birthday: Optional[date] = None,
    gender: Optional[str] = None,
    onboarding_completed: Optional[bool] = None,
) -> bool:
    """Update user profile. Returns True if successful."""
    with get_db() as conn:
        cursor = conn.cursor()

        updates = []
        values = []

        if birthday is not None:
            updates.append("birthday = ?")
            values.append(birthday.isoformat() if birthday else None)

        if gender is not None:
            updates.append("gender = ?")
            values.append(gender)

        if onboarding_completed is not None:
            updates.append("onboarding_completed = ?")
            values.append(1 if onboarding_completed else 0)

        if not updates:
            return False

        values.append(user_id)
        query = f"UPDATE user_profiles SET {', '.join(updates)} WHERE user_id = ?"
        cursor.execute(query, values)
        conn.commit()
        return cursor.rowcount > 0


# ===========================================================================
# Known Words CRUD Operations
# ===========================================================================


def add_known_words(user_id: int, words: List[str], source: str = "onboarding") -> int:
    """Add known words for a user. Returns count of words added."""
    # Local import avoids a circular dependency with word_bank.py
    from .word_bank import normalize_word_list

    normalized = normalize_word_list(words)
    if not normalized:
        return 0

    with get_db() as conn:
        cursor = conn.cursor()
        count = 0
        for word in normalized:
            try:
                cursor.execute(
                    "INSERT INTO known_words (user_id, word, source) VALUES (?, ?, ?)",
                    (user_id, word, source),
                )
                count += 1
            except sqlite3.IntegrityError:
                # Word already exists for this user
                pass
        conn.commit()
        return count


def get_known_words(user_id: int) -> List[str]:
    """Get all known words for a user."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT word FROM known_words WHERE user_id = ? AND learning_status = 'known' ORDER BY word",
            (user_id,),
        )
        return [row["word"] for row in cursor.fetchall()]


def remove_known_word(user_id: int, word: str) -> bool:
    """Remove a known word. Returns True if removed."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "DELETE FROM known_words WHERE user_id = ? AND word = ?",
            (user_id, word.strip().lower()),
        )
        conn.commit()
        return cursor.rowcount > 0


# ===========================================================================
# User Stories CRUD Operations
# ===========================================================================


def create_user_story(
    user_id: int,
    title: str,
    content: str,
    new_words: List[str],
) -> Optional[UserStory]:
    """Create a new story for a user."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO user_stories (user_id, title, content, new_words) VALUES (?, ?, ?, ?)",
            (user_id, title, content, json.dumps(new_words)),
        )
        story_id = cursor.lastrowid
        conn.commit()
        return get_user_story(story_id)


def get_user_story(story_id: int) -> Optional[UserStory]:
    """Get a story by ID."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM user_stories WHERE id = ?", (story_id,))
        row = cursor.fetchone()
        return UserStory.from_row(row) if row else None


def get_user_stories(user_id: int) -> List[UserStory]:
    """Get all stories for a user, ordered by creation date descending."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT * FROM user_stories WHERE user_id = ? ORDER BY created_at DESC",
            (user_id,),
        )
        return [UserStory.from_row(row) for row in cursor.fetchall()]


def mark_story_completed(story_id: int) -> bool:
    """Mark a story as completed. Returns True if successful."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE user_stories SET completed = 1 WHERE id = ?",
            (story_id,),
        )
        conn.commit()
        return cursor.rowcount > 0


# ===========================================================================
# Auth Token Operations
# ===========================================================================


def create_auth_token(user_id: int, token: str) -> bool:
    """Store an auth token for a user."""
    with get_db() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute(
                "INSERT INTO auth_tokens (user_id, token) VALUES (?, ?)",
                (user_id, token),
            )
            conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False


def get_user_by_token(token: str) -> Optional[User]:
    """Get user by auth token."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT u.* FROM users u
            JOIN auth_tokens t ON u.id = t.user_id
            WHERE t.token = ?
            """,
            (token,),
        )
        row = cursor.fetchone()
        return User.from_row(row) if row else None


def delete_auth_token(token: str) -> bool:
    """Delete an auth token (logout). Returns True if deleted."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM auth_tokens WHERE token = ?", (token,))
        conn.commit()
        return cursor.rowcount > 0


def delete_user_tokens(user_id: int) -> int:
    """Delete all tokens for a user. Returns count deleted."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM auth_tokens WHERE user_id = ?", (user_id,))
        conn.commit()
        return cursor.rowcount
