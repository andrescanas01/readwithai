"""Parent-selected practice preferences and immutable per-story teaching plans."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any, Literal

from .database import get_db
from .reading_curriculum import SKILLS, TOPICS, SkillId, StarterText, StoryPlan, TopicId

ReadingComfort = Literal["starting", "words", "sentences", "not_sure"]


def initialize_schema(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS reading_preferences (
            user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            comfort TEXT NOT NULL CHECK(comfort IN ('starting','words','sentences','not_sure')),
            practice_skill TEXT NOT NULL,
            topic TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS story_learning_plans (
            story_id INTEGER PRIMARY KEY REFERENCES user_stories(id) ON DELETE CASCADE,
            plan_json TEXT NOT NULL,
            content_source TEXT NOT NULL CHECK(content_source IN ('starter','generated','fallback')),
            comprehension_json TEXT,
            created_at TEXT NOT NULL
        )
    """)


def get_preferences(user_id: int) -> dict[str, Any]:
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM reading_preferences WHERE user_id = ?", (user_id,)
        ).fetchone()
        if row:
            return {
                "comfort": row["comfort"],
                "practice_skill": row["practice_skill"],
                "topic": row["topic"],
                "updated_at": row["updated_at"],
                "configured": True,
            }
        return {
            "comfort": "not_sure",
            "practice_skill": "short_a",
            "topic": "pets",
            "updated_at": None,
            "configured": False,
        }


def save_preferences(
    user_id: int, *, comfort: ReadingComfort, practice_skill: SkillId, topic: TopicId
) -> dict[str, Any]:
    if practice_skill not in SKILLS or topic not in TOPICS:
        raise ValueError("Unknown practice selection")
    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO reading_preferences(user_id,comfort,practice_skill,topic,updated_at) VALUES (?,?,?,?,?)
            ON CONFLICT(user_id) DO UPDATE SET comfort=excluded.comfort,practice_skill=excluded.practice_skill,
                topic=excluded.topic,updated_at=excluded.updated_at
        """,
            (
                user_id,
                comfort,
                practice_skill,
                topic,
                datetime.now(timezone.utc).isoformat(),
            ),
        )
    return get_preferences(user_id)


def create_planned_story(
    user_id: int,
    *,
    title: str,
    content: str,
    new_words: list[str],
    plan: StoryPlan,
    content_source: Literal["starter", "generated", "fallback"],
    comprehension: StarterText | None = None,
) -> int:
    """Store story + plan together; a failed plan save must not leave an orphan story."""
    with get_db() as conn:
        cursor = conn.execute(
            "INSERT INTO user_stories(user_id,title,content,new_words) VALUES (?,?,?,?)",
            (user_id, title, content, json.dumps(new_words)),
        )
        story_id = cursor.lastrowid
        if story_id is None:
            raise RuntimeError("Story creation failed")
        conn.execute(
            """
            INSERT INTO story_learning_plans(story_id,plan_json,content_source,comprehension_json,created_at)
            VALUES (?,?,?,?,?)
        """,
            (
                story_id,
                json.dumps(plan.to_dict()),
                content_source,
                json.dumps(asdict(comprehension)) if comprehension else None,
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        return story_id


def get_story_plan(user_id: int, story_id: int) -> dict[str, Any] | None:
    with get_db() as conn:
        row = conn.execute(
            """
            SELECT p.* FROM story_learning_plans p JOIN user_stories s ON s.id=p.story_id
            WHERE p.story_id=? AND s.user_id=?
        """,
            (story_id, user_id),
        ).fetchone()
        if row is None:
            return None
        return {
            "plan": json.loads(row["plan_json"]),
            "content_source": row["content_source"],
            "comprehension": json.loads(row["comprehension_json"])
            if row["comprehension_json"]
            else None,
        }
