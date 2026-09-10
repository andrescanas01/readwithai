"""Deterministic practice scheduling is not evidence of actual delayed learning."""

import sqlite3
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app import database, models, reading_practice, reading_progress
from app.learning_words import add_parent_words
from app.reading_curriculum import (
    make_story_plan,
    starter_for_plan,
    validate_planned_text,
)
from app.reading_preferences import create_planned_story, get_story_plan
from app.reading_progress import acquire_attempt, record_outcome, release_attempt
from app.stories import get_story


def finish(user_id, story_id, kind="independent", before=None):
    story = get_story(str(story_id))
    lease = acquire_attempt(user_id, story, str(uuid.uuid4()))
    if before:
        record_outcome(lease, event_id=str(uuid.uuid4()), word_index=0, kind=before)
    for index in range(len(story.words)):
        record_outcome(lease, event_id=str(uuid.uuid4()), word_index=index, kind=kind)
    release_attempt(lease)
    return lease.checkpoint.attempt_id


@pytest.fixture
def practice_reader(sample_user, monkeypatch):
    now = [datetime(2026, 9, 7, 12, tzinfo=timezone.utc)]
    monkeypatch.setattr(reading_practice, "_now", lambda: now[0])
    monkeypatch.setattr(reading_progress, "utc_now", lambda: now[0].isoformat())
    plan = make_story_plan([])
    text = starter_for_plan(plan)
    story_id = create_planned_story(
        sample_user.id,
        title=text.title,
        content=text.content,
        new_words=list(text.targets),
        plan=plan,
        content_source="starter",
        comprehension=text,
    )
    attempt_id = finish(sample_user.id, story_id, "manual")
    return sample_user.id, now, story_id, attempt_id


def start(user_id, stage="retry", words=None):
    return reading_practice.start_practice(
        user_id, words or ["cat"], stage, str(uuid.uuid4())
    )


def test_school_words_alone_create_no_practice_obligation_or_app_results(sample_user):
    add_parent_words(
        sample_user.id,
        ["dinosaur", "school"],
        source="dashboard_manual",
        learning_context="school",
    )
    assert reading_practice.practice_queue(sample_user.id)["items"] == []
    with pytest.raises(ValueError, match="not due"):
        start(sample_user.id, words=["school"])
    assert models.get_user_stories(sample_user.id) == []
    assert reading_progress.reading_summary(sample_user.id)["outcomes"] == {}


def test_retry_is_bounded_idempotent_and_never_overwrites_parent_knowledge(
    practice_reader,
):
    user_id, _, _, _ = practice_reader
    add_parent_words(
        user_id, ["cat"], source="dashboard_manual", learning_context="school"
    )
    item = next(
        item
        for item in reading_practice.practice_queue(user_id)["items"]
        if item["word"] == "cat"
    )
    assert item["parent_report"] == {"status": "known", "context": "school"}
    request = str(uuid.uuid4())
    created = reading_practice.start_practice(
        user_id, ["cat", "mat", "sat"], "retry", request
    )
    assert (
        reading_practice.start_practice(
            user_id, ["cat", "mat", "sat"], "retry", request
        )
        == created
    )
    with pytest.raises(ValueError, match="different practice"):
        reading_practice.start_practice(user_id, ["cat"], "retry", request)
    with pytest.raises(ValueError, match="one to three"):
        start(user_id, words=["cat", "mat", "sat", "a"])
    with database.get_db() as conn:
        assert (
            conn.execute("SELECT COUNT(*) FROM reading_practice_rounds").fetchone()[0]
            == 1
        )
    retry_attempt = finish(
        user_id, created["story_id"], "independent", before="unscorable"
    )
    saved = reading_practice.save_parent_observation(
        user_id, retry_attempt, caregiver_support="none"
    )
    assert saved["practice"]["independent_delayed_words"] == []
    assert models.get_known_words(user_id) == ["cat"]


def test_day_one_and_week_one_wait_for_elapsed_time_then_offer_a_genuinely_different_text(
    practice_reader,
):
    user_id, now, source_id, _ = practice_reader
    retry = start(user_id)
    finish(user_id, retry["story_id"])
    item = next(
        item
        for item in reading_practice.practice_queue(user_id)["items"]
        if item["word"] == "cat"
    )
    assert item["stage"] == "day1" and item["available"] is False
    with pytest.raises(ValueError, match="not due"):
        start(user_id, "day1")
    now[0] += timedelta(days=1)
    day1 = start(user_id, "day1")
    first_attempt = finish(user_id, day1["story_id"])
    assert (
        reading_practice.learning_summary(user_id, first_attempt)["practice"][
            "independent_delayed_words"
        ]
        == []
    )
    summary = reading_practice.save_parent_observation(
        user_id, first_attempt, caregiver_support="none"
    )
    assert summary["practice"]["independent_delayed_words"] == ["cat"]
    with pytest.raises(ValueError, match="not due"):
        start(user_id, "day7")
    now[0] += timedelta(days=6)
    day7 = start(user_id, "day7")
    finish(user_id, day7["story_id"])
    transfer = start(user_id, "transfer")
    text = models.get_user_story(transfer["story_id"]).content
    assert text != models.get_user_story(source_id).content
    plan = get_story_plan(user_id, transfer["story_id"])["plan"]
    assert plan["skill_id"] == "short_a"
    assert validate_planned_text(text, make_story_plan([])) == []
    finish(user_id, transfer["story_id"])
    assert "cat" not in {
        item["word"] for item in reading_practice.practice_queue(user_id)["items"]
    }


@pytest.mark.parametrize(
    ("kind", "before", "adult_help"),
    [
        ("manual", None, "none"),
        ("independent", "help", "none"),
        ("independent", "unscorable", "none"),
        ("independent", "incorrect", "none"),
        ("independent", None, "helped"),
        ("independent", None, "uncertain"),
    ],
)
def test_imitation_manual_uncertainty_and_adult_help_are_not_independent_delayed_results(
    practice_reader, kind, before, adult_help
):
    user_id, now, _, _ = practice_reader
    first = start(user_id)
    finish(user_id, first["story_id"])
    now[0] += timedelta(days=1)
    later = start(user_id, "day1")
    attempt = finish(user_id, later["story_id"], kind, before)
    saved = reading_practice.save_parent_observation(
        user_id, attempt, caregiver_support=adult_help
    )
    assert saved["practice"]["independent_delayed_words"] == []
    assert (
        saved["counts"][
            "assisted" if before == "help" and kind == "independent" else kind
        ]
        == 1
    )


def test_comprehension_is_grounded_optional_correctable_and_separate_from_asr_and_completion(
    practice_reader,
):
    user_id, _, _, attempt = practice_reader
    baseline = reading_progress.reading_summary(user_id)
    summary = reading_practice.learning_summary(user_id, attempt)
    assert summary["parent_observation"] is None
    assert summary["comprehension"] == {
        "question": "What did the cat sit on?",
        "evidence": "A cat sat on a mat.",
    }
    saved = reading_practice.save_parent_observation(
        user_id, attempt, comprehension="with_support"
    )
    assert saved["parent_observation"]["comprehension"] == "with_support"
    reading_practice.save_parent_observation(
        user_id, attempt, comprehension="explained"
    )
    database.init_database()
    assert (
        reading_practice.learning_summary(user_id, attempt)["parent_observation"][
            "comprehension"
        ]
        == "explained"
    )
    assert reading_progress.reading_summary(user_id) == baseline
    assert models.get_known_words(user_id) == []
    with database.get_db() as conn:
        assert (
            conn.execute("SELECT COUNT(*) FROM reading_parent_observations").fetchone()[
                0
            ]
            == 1
        )


def test_incomplete_and_word_only_practice_cannot_create_comprehension(practice_reader):
    user_id, _, _, _ = practice_reader
    practice = start(user_id)
    story = get_story(str(practice["story_id"]))
    lease = acquire_attempt(user_id, story, "pending")
    with pytest.raises(ValueError, match="Finish this reading"):
        reading_practice.save_parent_observation(
            user_id, lease.checkpoint.attempt_id, comprehension="explained"
        )
    release_attempt(lease)
    attempt = finish(user_id, practice["story_id"])
    assert reading_practice.learning_summary(user_id, attempt)["comprehension"] is None
    with pytest.raises(ValueError, match="word-only"):
        reading_practice.save_parent_observation(
            user_id, attempt, comprehension="explained"
        )


def test_late_reviews_and_rereads_never_become_in_window_retention_evidence(
    practice_reader,
):
    user_id, now, _, _ = practice_reader
    first = start(user_id)
    finish(user_id, first["story_id"])
    now[0] += timedelta(days=8)
    day1 = start(user_id, "day1")
    attempt = finish(user_id, day1["story_id"])
    observed = reading_practice.save_parent_observation(
        user_id, attempt, caregiver_support="none"
    )
    assert observed["practice"]["elapsed_hours"] == {"cat": 192}
    assert observed["practice"]["independent_delayed_words"] == []
    with pytest.raises(ValueError, match="not due"):
        start(user_id, "day7")
    story = get_story(str(day1["story_id"]))
    lease = acquire_attempt(user_id, story, "reread", reread=True)
    record_outcome(lease, event_id="reread-cat", word_index=0, kind="independent")
    observed = reading_practice.save_parent_observation(
        user_id, lease.checkpoint.attempt_id, caregiver_support="none"
    )
    assert observed["practice"]["first_attempt"] is False
    assert observed["practice"]["independent_delayed_words"] == []


@pytest.mark.parametrize("selection", list(reading_practice.TRANSFER_TEXTS))
def test_each_draft_transfer_text_uses_its_frozen_focus_and_budget(selection):
    skill, topic = selection
    plan = make_story_plan([], skill, topic)
    content = reading_practice.TRANSFER_TEXTS[selection]
    assert validate_planned_text(content, plan) == []
    assert content != starter_for_plan(plan).content


def test_ownership_and_failed_practice_write_are_safe(
    practice_reader,
):
    user_id, _, _, attempt = practice_reader
    stranger = models.create_user("different-family", "test")
    with pytest.raises(KeyError):
        reading_practice.learning_summary(stranger.id, attempt)
    with pytest.raises(KeyError):
        reading_practice.save_parent_observation(
            stranger.id, attempt, comprehension="explained"
        )
    before = len(models.get_user_stories(user_id))
    with database.get_db() as conn:
        conn.execute("""CREATE TRIGGER fail_practice BEFORE INSERT ON reading_practice_words
            BEGIN SELECT RAISE(ABORT, 'injected practice failure'); END""")
    with pytest.raises(sqlite3.IntegrityError, match="injected practice failure"):
        start(user_id)
    assert len(models.get_user_stories(user_id)) == before
    with database.get_db() as conn:
        assert (
            conn.execute("SELECT COUNT(*) FROM reading_practice_rounds").fetchone()[0]
            == 0
        )
