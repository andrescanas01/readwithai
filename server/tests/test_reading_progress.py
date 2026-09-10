"""Behavioral checks for durable progress, provenance, migration, and ownership."""

from dataclasses import replace
import sqlite3
from unittest.mock import patch

import pytest

from app import database, models
from app.reading_progress import (
    ProgressConflict, acquire_attempt, attempt_events, latest_checkpoint,
    reading_summary, record_outcome, release_attempt, renew_attempt,
)
from app.stories import Story


@pytest.fixture
def story(sample_user) -> Story:
    saved = models.create_user_story(sample_user.id, "Small story", "cat dog sun", ["sun"])
    return Story(str(saved.id), saved.title, "test", saved.content)


def test_initialization_is_additive_and_does_not_invent_reading(sample_user, story: Story) -> None:
    models.add_known_words(sample_user.id, ["cat", "school"], "dashboard_manual")
    database.init_database()
    database.init_database()
    assert models.get_known_words(sample_user.id) == ["cat", "school"]
    assert models.get_user_story(int(story.id)).content == "cat dog sun"
    assert reading_summary(sample_user.id) == {"stories": [], "completed_attempts": 0, "outcomes": {}}


def test_checkpoint_survives_release_and_reacquisition(sample_user, story: Story) -> None:
    first = acquire_attempt(sample_user.id, story, "socket-1")
    assert reading_summary(sample_user.id)["stories"] == []
    renew_attempt(first, started=True)
    saved = record_outcome(first, event_id="word-1", word_index=0, kind="independent")
    release_attempt(first)
    resumed = acquire_attempt(sample_user.id, story, "socket-2")
    assert resumed.checkpoint == saved
    assert resumed.checkpoint.current_index == 1
    assert resumed.resume_token == first.resume_token
    assert [event["kind"] for event in attempt_events(sample_user.id, saved.attempt_id)] == ["independent"]


def test_duplicate_event_does_not_advance_or_count_twice(sample_user, story: Story) -> None:
    lease = acquire_attempt(sample_user.id, story, "socket")
    first = record_outcome(lease, event_id="once", word_index=0, kind="manual")
    repeated = record_outcome(lease, event_id="once", word_index=0, kind="manual")
    assert repeated == first
    assert reading_summary(sample_user.id)["outcomes"] == {"manual": 1}
    assert first.current_index == 1
    with pytest.raises(ProgressConflict, match="event_conflict"):
        record_outcome(lease, event_id="once", word_index=0, kind="independent")


def test_lost_reconnect_handshake_can_retry_with_last_acknowledged_credential(sample_user, story: Story) -> None:
    initial = acquire_attempt(sample_user.id, story, "initial")
    record_outcome(initial, event_id="saved", word_index=0, kind="manual")
    lost = acquire_attempt(sample_user.id, story, "lost-handshake",
                           attempt_id=initial.checkpoint.attempt_id, resume_token=initial.resume_token)
    resumed = acquire_attempt(sample_user.id, story, "retry-handshake",
                              attempt_id=initial.checkpoint.attempt_id, resume_token=initial.resume_token)
    assert resumed.checkpoint.current_index == 1
    with pytest.raises(ProgressConflict, match="attempt_replaced"):
        record_outcome(lost, event_id="late", word_index=1, kind="manual")
    assert len(attempt_events(sample_user.id, resumed.checkpoint.attempt_id)) == 1


def test_repeated_reread_request_after_lost_ack_creates_one_attempt(sample_user, story: Story) -> None:
    original = acquire_attempt(sample_user.id, story, "original")
    record_outcome(original, event_id="original-word", word_index=0, kind="independent")
    release_attempt(original)
    first = acquire_attempt(sample_user.id, story, "reread-1", reread=True, start_request_id="one-new-reading")
    retry = acquire_attempt(sample_user.id, story, "reread-2", reread=True, start_request_id="one-new-reading")
    assert retry.checkpoint.attempt_id == first.checkpoint.attempt_id
    assert retry.checkpoint.current_index == 0
    assert len(attempt_events(sample_user.id, original.checkpoint.attempt_id)) == 1
    with database.get_db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM reading_attempts WHERE user_id = ?", (sample_user.id,)).fetchone()[0] == 2


def test_takeover_revokes_old_reconnect_credential(sample_user, story: Story) -> None:
    first = acquire_attempt(sample_user.id, story, "old-tab")
    current = acquire_attempt(sample_user.id, story, "new-tab", take_over=True)
    assert current.resume_token != first.resume_token
    with pytest.raises(ProgressConflict, match="session_in_use"):
        acquire_attempt(sample_user.id, story, "old-tab-reconnect",
                        attempt_id=first.checkpoint.attempt_id, resume_token=first.resume_token)


def test_assistance_and_manual_completion_do_not_become_independent_mastery(sample_user, story: Story) -> None:
    lease = acquire_attempt(sample_user.id, story, "socket")
    record_outcome(lease, event_id="help", word_index=0, kind="help")
    record_outcome(lease, event_id="first-word", word_index=0, kind="independent")
    record_outcome(lease, event_id="second-word", word_index=1, kind="independent")
    complete = record_outcome(lease, event_id="last-word", word_index=2, kind="manual")
    assert complete.complete is True
    assert complete.current_index == 3
    assert models.get_user_story(int(story.id)).completed is True
    assert reading_summary(sample_user.id)["outcomes"] == {"assisted": 1, "help": 1, "independent": 1, "manual": 1}
    assert models.get_known_words(sample_user.id) == []
    assert reading_summary(sample_user.id)["completed_attempts"] == 1


def test_debounced_errors_and_unscorable_audio_do_not_move_position(sample_user, story: Story) -> None:
    lease = acquire_attempt(sample_user.id, story, "socket")
    first = record_outcome(lease, event_id="failure-1", word_index=0, kind="incorrect", attempts_count=1)
    duplicate = record_outcome(lease, event_id="debounced", word_index=0, kind="incorrect", attempts_count=1)
    assert first == duplicate
    uncertain = record_outcome(lease, event_id="unclear", word_index=0, kind="unscorable")
    assert uncertain.current_index == 0
    assert reading_summary(sample_user.id)["outcomes"] == {"incorrect": 1, "unscorable": 1}


def test_resume_token_fences_old_socket_and_old_cleanup_cannot_release_new_owner(sample_user, story: Story) -> None:
    old = acquire_attempt(sample_user.id, story, "old-socket")
    resumed = acquire_attempt(sample_user.id, story, "new-socket",
                              attempt_id=old.checkpoint.attempt_id, resume_token=old.resume_token)
    release_attempt(old)
    with pytest.raises(ProgressConflict, match="attempt_replaced"):
        record_outcome(old, event_id="late", word_index=0, kind="independent")
    assert renew_attempt(resumed).attempt_id == old.checkpoint.attempt_id
    assert record_outcome(resumed, event_id="current", word_index=0, kind="manual").current_index == 1


def test_competing_tab_requires_explicit_takeover_or_lease_expiry(sample_user, story: Story) -> None:
    first = acquire_attempt(sample_user.id, story, "first-tab")
    with pytest.raises(ProgressConflict, match="session_in_use"):
        acquire_attempt(sample_user.id, story, "second-tab")
    second = acquire_attempt(sample_user.id, story, "second-tab", take_over=True)
    with pytest.raises(ProgressConflict, match="attempt_replaced"):
        renew_attempt(first)
    with patch("app.reading_progress.time.time", return_value=10**12):
        recovered = acquire_attempt(sample_user.id, story, "after-crash")
    assert recovered.checkpoint.attempt_id == second.checkpoint.attempt_id
    assert recovered.checkpoint.current_index == 0


def test_reread_preserves_history_and_uses_a_new_attempt(sample_user, story: Story) -> None:
    lease = acquire_attempt(sample_user.id, story, "socket")
    for index in range(3):
        record_outcome(lease, event_id=f"word-{index}", word_index=index, kind="manual")
    new = acquire_attempt(sample_user.id, story, "reread-socket", reread=True,
                          attempt_id=lease.checkpoint.attempt_id, resume_token=lease.resume_token)
    assert new.checkpoint.current_index == 0
    assert new.checkpoint.complete is False
    assert new.checkpoint.attempt_id != lease.checkpoint.attempt_id
    assert len(attempt_events(sample_user.id, lease.checkpoint.attempt_id)) == 3
    assert reading_summary(sample_user.id)["completed_attempts"] == 1
    assert latest_checkpoint(sample_user.id, story.id) == new.checkpoint


def test_changed_story_requires_an_explicit_new_attempt(sample_user, story: Story) -> None:
    lease = acquire_attempt(sample_user.id, story, "socket")
    record_outcome(lease, event_id="old-word", word_index=0, kind="independent")
    release_attempt(lease)
    changed = replace(story, content="dog cat moon")
    with pytest.raises(ProgressConflict, match="story_changed"):
        acquire_attempt(sample_user.id, changed, "new-socket")
    fresh = acquire_attempt(sample_user.id, changed, "new-socket", reread=True)
    assert fresh.checkpoint.current_index == 0
    assert fresh.checkpoint.story_version != lease.checkpoint.story_version
    assert attempt_events(sample_user.id, lease.checkpoint.attempt_id)[0]["word"] == "cat"


def test_other_learner_cannot_resume_or_record_against_an_attempt(sample_user, story: Story) -> None:
    first = acquire_attempt(sample_user.id, story, "owner")
    other = models.create_user("other-reader", "test-hash")
    with pytest.raises(ProgressConflict, match="attempt_unavailable"):
        acquire_attempt(other.id, story, "other", attempt_id=first.checkpoint.attempt_id, resume_token=first.resume_token)
    with pytest.raises(ProgressConflict, match="attempt_replaced"):
        record_outcome(replace(first, user_id=other.id), event_id="foreign", word_index=0, kind="manual")
    assert latest_checkpoint(other.id, story.id) is None
    assert attempt_events(other.id, first.checkpoint.attempt_id) == []


def test_failed_write_rolls_back_both_outcome_and_position(sample_user, story: Story) -> None:
    lease = acquire_attempt(sample_user.id, story, "socket")
    with database.get_db() as conn:
        conn.execute("""
            CREATE TRIGGER fail_checkpoint BEFORE UPDATE OF current_index ON reading_attempts
            BEGIN SELECT RAISE(ABORT, 'injected disk write failure'); END
        """)
    with pytest.raises(sqlite3.IntegrityError, match="injected disk write failure"):
        record_outcome(lease, event_id="not-saved", word_index=0, kind="independent")
    assert latest_checkpoint(sample_user.id, story.id) == lease.checkpoint
    assert attempt_events(sample_user.id, lease.checkpoint.attempt_id) == []


@pytest.mark.parametrize("index", [-1, 1, True, 0.5])
def test_invalid_or_skipped_positions_cannot_manufacture_progress(sample_user, story: Story, index) -> None:
    lease = acquire_attempt(sample_user.id, story, "socket")
    with pytest.raises((ValueError, ProgressConflict)):
        record_outcome(lease, event_id="invalid", word_index=index, kind="independent")
    assert latest_checkpoint(sample_user.id, story.id).current_index == 0
    assert attempt_events(sample_user.id, lease.checkpoint.attempt_id) == []
