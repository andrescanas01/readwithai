"""Preferences must not turn parent choices or imports into assessment outcomes."""

import sqlite3

import pytest

from app import database, models
from app.reading_curriculum import make_story_plan, starter_for_plan
from app.reading_preferences import (
    create_planned_story,
    get_preferences,
    get_story_plan,
    save_preferences,
)
from app.reading_progress import reading_summary


def test_no_preferences_is_a_default_not_a_placement_result(sample_user):
    preferences = get_preferences(sample_user.id)
    assert preferences == {
        "comfort": "not_sure",
        "practice_skill": "short_a",
        "topic": "pets",
        "updated_at": None,
        "configured": False,
    }
    assert reading_summary(sample_user.id)["outcomes"] == {}
    assert models.get_known_words(sample_user.id) == []


def test_parent_selection_survives_initialization_and_school_import_does_not_change_skill(
    sample_user,
):
    preferences = save_preferences(
        sample_user.id, comfort="words", practice_skill="short_vowels", topic="home"
    )
    models.add_known_words(sample_user.id, ["dinosaur", "elephant"])
    database.init_database()
    assert get_preferences(sample_user.id) == preferences
    assert preferences["practice_skill"] == "short_vowels"
    assert reading_summary(sample_user.id)["outcomes"] == {}


def test_starter_creates_no_known_words_or_earned_reading_and_preserves_its_plan(
    sample_user,
):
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
    saved = get_story_plan(sample_user.id, story_id)
    assert saved["plan"]["version"] == plan.version
    assert saved["plan"]["review_status"] == "awaiting_educator_review"
    assert saved["comprehension"]["evidence"] in models.get_user_story(story_id).content
    assert models.get_known_words(sample_user.id) == []
    assert reading_summary(sample_user.id)["outcomes"] == {}
    other = models.create_user("other-parent", "test")
    assert get_story_plan(other.id, story_id) is None


def test_failed_plan_write_rolls_back_the_story_as_well(sample_user):
    plan = make_story_plan([])
    with database.get_db() as conn:
        conn.execute("""CREATE TRIGGER fail_plan BEFORE INSERT ON story_learning_plans
            BEGIN SELECT RAISE(ABORT, 'injected plan failure'); END""")
    with pytest.raises(sqlite3.IntegrityError, match="injected plan failure"):
        create_planned_story(
            sample_user.id,
            title="Not saved",
            content="A cat sat.",
            new_words=["cat"],
            plan=plan,
            content_source="starter",
        )
    assert models.get_user_stories(sample_user.id) == []
