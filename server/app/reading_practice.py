"""Optional, bounded practice and parent observations; never a mastery assessment.

The first-pilot schedule is retry, 24-hour review, 7-day review, then new-text
practice where the draft curriculum provides it. Read operations have no effects.
Async callers must use asyncio.to_thread for repository operations.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from .database import get_db
from .reading_curriculum import VERSION, make_story_plan, validate_planned_text
from .reading_practice_evidence import (
    EVIDENCE_VERSION,
    first_started_attempt,
    word_evidence,
)

PracticeStage = Literal["retry", "day1", "day7", "transfer"]
CaregiverSupport = Literal["none", "helped", "uncertain"]
ComprehensionObservation = Literal["explained", "with_support", "uncertain"]
STAGE_LABELS = {
    "retry": "Try again",
    "day1": "One-day review",
    "day7": "One-week review",
    "transfer": "A new short text",
}
TRANSFER_TEXTS = {
    ("short_a", "pets"): "The cat is on a mat. A cat sat on the mat.",
    ("short_a", "home"): "The cap is on a mat. A cat is on the mat.",
    ("short_a", "outdoors"): "The man is in a van. A man ran. The van is for the man.",
    ("short_vowels", "pets"): "A dog can hop on a log. The dog is on the log.",
    ("short_vowels", "home"): "A pet is on the red bed. The bed is for the pet.",
    ("short_vowels", "outdoors"): "A bug is in the sun. The bug is on the log.",
    ("sh_digraph", "pets"): "A fish is in the shop. The shop is for the fish.",
    (
        "sh_digraph",
        "home",
    ): "The shell is in the dish. A dish is for a shell.",
    (
        "sh_digraph",
        "outdoors",
    ): "A shell is in the shop. The shop is shut. A shell is at a shop.",
}


def initialize_schema(conn: sqlite3.Connection) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS reading_practice_rounds (
        id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        story_id INTEGER NOT NULL UNIQUE REFERENCES user_stories(id) ON DELETE CASCADE,
        stage TEXT NOT NULL CHECK(stage IN ('retry','day1','day7','transfer')),
        request_id TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE(user_id,request_id)
    )""")
    conn.execute("""CREATE TABLE IF NOT EXISTS reading_practice_words (
        round_id TEXT NOT NULL REFERENCES reading_practice_rounds(id) ON DELETE CASCADE,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, word TEXT NOT NULL,
        stage TEXT NOT NULL, source_event TEXT NOT NULL REFERENCES reading_outcomes(event_id),
        PRIMARY KEY(round_id,word), UNIQUE(user_id,word,stage)
    )""")
    conn.execute("""CREATE TABLE IF NOT EXISTS reading_parent_observations (
        attempt_id TEXT PRIMARY KEY REFERENCES reading_attempts(id) ON DELETE CASCADE,
        caregiver_support TEXT CHECK(caregiver_support IN ('none','helped','uncertain')),
        comprehension TEXT CHECK(comprehension IN ('explained','with_support','uncertain')),
        updated_at TEXT NOT NULL
    )""")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _transfer(
    conn: sqlite3.Connection, user_id: int, source: sqlite3.Row
) -> tuple[str, dict[str, Any]] | None:
    row = conn.execute(
        "SELECT plan_json FROM story_learning_plans WHERE story_id=?",
        (source["story_id"],),
    ).fetchone()
    if not row:
        return None
    plan = json.loads(row["plan_json"])
    if plan["version"] != VERSION:
        return None
    content = TRANSFER_TEXTS.get((plan["skill_id"], plan["topic"]))
    if not content or source["word"] not in plan["target_words"]:
        return None
    normalized = " ".join(content.lower().split())
    previous = conn.execute(
        "SELECT DISTINCT story_content FROM reading_attempts WHERE user_id=? AND started_at IS NOT NULL",
        (user_id,),
    ).fetchall()
    if any(" ".join(item[0].lower().split()) == normalized for item in previous):
        return None
    return content, plan


def _queue(
    conn: sqlite3.Connection, user_id: int, now: datetime
) -> list[dict[str, Any]]:
    # A parent import alone cannot enter the practice queue. Practice also cannot
    # perpetually create new practice obligations from its own observations.
    sources = conn.execute(
        """
        SELECT * FROM (
            SELECT o.*,a.story_id,a.story_content,
              ROW_NUMBER() OVER(PARTITION BY o.word ORDER BY o.created_at DESC,o.rowid DESC) AS rank
            FROM reading_outcomes o JOIN reading_attempts a ON a.id=o.attempt_id
            WHERE a.user_id=? AND o.kind IN ('assisted','manual','incorrect','unscorable','help')
              AND NOT EXISTS(SELECT 1 FROM reading_practice_rounds r WHERE CAST(r.story_id AS TEXT)=a.story_id AND r.user_id=a.user_id)
        ) WHERE rank=1 ORDER BY created_at DESC LIMIT 40
    """,
        (user_id,),
    ).fetchall()
    rounds = conn.execute(
        """
        SELECT w.word,r.*,MIN(a.completed_at) AS completed_at
        FROM reading_practice_words w JOIN reading_practice_rounds r ON r.id=w.round_id
        LEFT JOIN reading_attempts a ON a.user_id=r.user_id AND a.story_id=CAST(r.story_id AS TEXT)
        WHERE r.user_id=? GROUP BY w.word,r.id
    """,
        (user_id,),
    ).fetchall()
    by_word: dict[str, dict[str, sqlite3.Row]] = {}
    for row in rounds:
        by_word.setdefault(row["word"], {})[row["stage"]] = row
    reports = {
        row["word"]: {
            "status": row["learning_status"],
            "context": row["learning_context"],
        }
        for row in conn.execute("SELECT * FROM known_words WHERE user_id=?", (user_id,))
    }
    items = []
    for source in sources:
        word = source["word"]
        if not word.isalpha():
            continue
        history = by_word.get(word, {})
        stage, due = "retry", now
        retry = history.get("retry")
        if retry and retry["completed_at"]:
            anchor = datetime.fromisoformat(retry["completed_at"])
            stage, due = "day1", anchor + timedelta(days=1)
            if history.get("day1") and history["day1"]["completed_at"]:
                stage, due = (
                    "day7",
                    max(
                        anchor + timedelta(days=7),
                        datetime.fromisoformat(history["day1"]["completed_at"])
                        + timedelta(days=1),
                    ),
                )
            if history.get("day7") and history["day7"]["completed_at"]:
                stage, due = "transfer", now
                if (
                    not history.get("transfer")
                    and _transfer(conn, user_id, source) is None
                ):
                    continue
        current = history.get(stage)
        if current and current["completed_at"]:
            continue
        items.append(
            {
                "word": word,
                "stage": stage,
                "label": STAGE_LABELS[stage],
                "due_at": due.isoformat(),
                "available": now >= due,
                "story_id": current["story_id"] if current else None,
                "reason": source["kind"],
                "source_event": source["event_id"],
                "parent_report": reports.get(word),
            }
        )
    return sorted(
        items, key=lambda item: (not item["available"], item["due_at"], item["word"])
    )


def practice_queue(user_id: int) -> dict[str, Any]:
    with get_db() as conn:
        conn.execute("BEGIN")
        return {
            "items": _queue(conn, user_id, _now()),
            "max_words": 3,
            "schedule_version": "first-attempt-v1",
        }


def start_practice(
    user_id: int, words: list[str], stage: PracticeStage, request_id: str
) -> dict[str, Any]:
    if (
        not 1 <= len(words) <= 3
        or len(set(words)) != len(words)
        or stage not in STAGE_LABELS
    ):
        raise ValueError("Choose one to three different practice words")
    with get_db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute(
            "SELECT * FROM reading_practice_rounds WHERE user_id=? AND request_id=?",
            (user_id, request_id),
        ).fetchone()
        if existing:
            original = {
                row[0]
                for row in conn.execute(
                    "SELECT word FROM reading_practice_words WHERE round_id=?",
                    (existing["id"],),
                )
            }
            if original != set(words) or existing["stage"] != stage:
                raise ValueError("This request already belongs to a different practice")
            return {"story_id": existing["story_id"], "stage": stage}
        queue = {item["word"]: item for item in _queue(conn, user_id, _now())}
        if any(
            word not in queue
            or not queue[word]["available"]
            or queue[word]["stage"] != stage
            for word in words
        ):
            raise ValueError(
                "These words are not due for this practice. Refresh the choices."
            )
        existing_stories = {
            queue[word]["story_id"]
            for word in words
            if queue[word]["story_id"] is not None
        }
        if existing_stories:
            if len(existing_stories) == 1 and all(
                queue[word]["story_id"] is not None for word in words
            ):
                return {"story_id": existing_stories.pop(), "stage": stage}
            raise ValueError("Resume the saved practice before starting another set")
        content = " ".join(word.capitalize() + "." for word in words)
        plan = None
        if stage == "transfer":
            if len(words) != 1:
                raise ValueError("Choose one target for new-text practice")
            source = conn.execute(
                """SELECT o.word,a.story_id FROM reading_outcomes o
                JOIN reading_attempts a ON a.id=o.attempt_id WHERE o.event_id=? AND a.user_id=?""",
                (queue[words[0]]["source_event"], user_id),
            ).fetchone()
            transfer = _transfer(conn, user_id, source)
            if transfer is None:
                raise ValueError(
                    "A new text is not available for this word in the draft collection"
                )
            content, original_plan = transfer
            plan = make_story_plan(
                original_plan["familiar_words"],
                original_plan["skill_id"],
                original_plan["topic"],
            )
            if validate_planned_text(content, plan):
                raise ValueError("The new text did not fit the practice focus")
        cursor = conn.execute(
            "INSERT INTO user_stories(user_id,title,content,new_words) VALUES (?,?,?,?)",
            (user_id, STAGE_LABELS[stage] + ": " + ", ".join(words), content, "[]"),
        )
        story_id = cursor.lastrowid
        now, round_id = _now().isoformat(), str(uuid.uuid4())
        if plan:
            conn.execute(
                "INSERT INTO story_learning_plans(story_id,plan_json,content_source,created_at) VALUES (?,?,?,?)",
                (story_id, json.dumps(plan.to_dict()), "starter", now),
            )
        conn.execute(
            "INSERT INTO reading_practice_rounds VALUES (?,?,?,?,?,?)",
            (round_id, user_id, story_id, stage, request_id, now),
        )
        for word in words:
            conn.execute(
                "INSERT INTO reading_practice_words VALUES (?,?,?,?,?)",
                (round_id, user_id, word, stage, queue[word]["source_event"]),
            )
        return {"story_id": story_id, "stage": stage}


def learning_summary(user_id: int, attempt_id: str) -> dict[str, Any]:
    with get_db() as conn:
        conn.execute("BEGIN")
        attempt = conn.execute(
            "SELECT * FROM reading_attempts WHERE id=? AND user_id=?",
            (attempt_id, user_id),
        ).fetchone()
        if not attempt:
            raise KeyError("Reading attempt not found")
        counts = {
            row["kind"]: row["count"]
            for row in conn.execute(
                "SELECT kind,COUNT(*) AS count FROM reading_outcomes WHERE attempt_id=? GROUP BY kind",
                (attempt_id,),
            )
        }
        observation = conn.execute(
            "SELECT * FROM reading_parent_observations WHERE attempt_id=?",
            (attempt_id,),
        ).fetchone()
        practice = conn.execute(
            "SELECT * FROM reading_practice_rounds WHERE user_id=? AND CAST(story_id AS TEXT)=?",
            (user_id, attempt["story_id"]),
        ).fetchone()
        targets = (
            [
                row[0]
                for row in conn.execute(
                    "SELECT word FROM reading_practice_words WHERE round_id=? ORDER BY word",
                    (practice["id"],),
                )
            ]
            if practice
            else []
        )
        first_attempt = first_started_attempt(conn, user_id, attempt["story_id"])
        evidence = [
            word_evidence(
                conn,
                user_id=user_id,
                word=word,
                stage=practice["stage"],
                attempt=attempt,
            )
            for word in targets
        ]
        qualifying = [
            item["word"]
            for item in evidence
            if item["qualified"] and item["stage"] in {"day1", "day7"}
        ]
        transfer_words = [
            item["word"]
            for item in evidence
            if item["qualified"] and item["stage"] == "transfer"
        ]
        elapsed_hours = {
            item["word"]: item["elapsed_hours"]
            for item in evidence
            if item["elapsed_hours"] is not None
        }
        saved_plan = conn.execute(
            "SELECT comprehension_json FROM story_learning_plans WHERE story_id=?",
            (attempt["story_id"],),
        ).fetchone()
        discussion = json.loads(saved_plan[0]) if saved_plan and saved_plan[0] else None
        grounded = discussion and discussion["evidence"] in attempt["story_content"]
        question = (
            discussion["question"]
            if grounded
            else "Tell a grown-up one thing that happened in the story. Which part tells you that?"
        )
        story_evidence = (
            discussion["evidence"] if grounded else attempt["story_content"]
        )
        next_activity = "Choose another short reading together. School and home words remain familiar."
        if (
            counts.get("assisted")
            or counts.get("manual")
            or counts.get("incorrect")
            or counts.get("unscorable")
            or counts.get("help")
        ):
            next_activity = "If your child feels ready, revisit up to three words. Unclear audio or moving past a word does not undo school learning."
        if practice:
            next_activity = "This was optional practice. Later reviews become available after a day and a week; finishing is not proof of retention."
        return {
            "attempt_id": attempt_id,
            "complete": bool(attempt["completed_at"]),
            "counts": counts,
            "parent_observation": {
                "caregiver_support": observation["caregiver_support"],
                "comprehension": observation["comprehension"],
            }
            if observation
            else None,
            "practice": {
                "stage": practice["stage"],
                "targets": targets,
                "independent_delayed_words": qualifying,
                "independent_new_text_words": transfer_words,
                "elapsed_hours": elapsed_hours,
                "first_attempt": bool(first_attempt and first_attempt[0] == attempt_id),
                "evidence_version": EVIDENCE_VERSION,
                "word_evidence": evidence,
            }
            if practice
            else None,
            "comprehension": {"question": question, "evidence": story_evidence}
            if attempt["completed_at"]
            and (not practice or practice["stage"] == "transfer")
            else None,
            "next_activity": next_activity,
        }


def save_parent_observation(
    user_id: int,
    attempt_id: str,
    *,
    caregiver_support: CaregiverSupport | None = None,
    comprehension: ComprehensionObservation | None = None,
) -> dict[str, Any]:
    with get_db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        attempt = conn.execute(
            "SELECT * FROM reading_attempts WHERE id=? AND user_id=?",
            (attempt_id, user_id),
        ).fetchone()
        if not attempt:
            raise KeyError("Reading attempt not found")
        if not attempt["completed_at"]:
            raise ValueError("Finish this reading before adding an observation")
        if caregiver_support not in {
            None,
            "none",
            "helped",
            "uncertain",
        } or comprehension not in {None, "explained", "with_support", "uncertain"}:
            raise ValueError("Unknown parent observation")
        if caregiver_support is None and comprehension is None:
            raise ValueError("Choose an observation or skip without saving")
        if comprehension is not None:
            practice = conn.execute(
                "SELECT stage FROM reading_practice_rounds WHERE user_id=? AND CAST(story_id AS TEXT)=?",
                (user_id, attempt["story_id"]),
            ).fetchone()
            if practice and practice[0] != "transfer":
                raise ValueError(
                    "A word-only practice has no story comprehension question"
                )
        conn.execute(
            """INSERT INTO reading_parent_observations VALUES (?,?,?,?)
            ON CONFLICT(attempt_id) DO UPDATE SET caregiver_support=COALESCE(excluded.caregiver_support,caregiver_support),
            comprehension=COALESCE(excluded.comprehension,comprehension),updated_at=excluded.updated_at""",
            (attempt_id, caregiver_support, comprehension, _now().isoformat()),
        )
    return learning_summary(user_id, attempt_id)
