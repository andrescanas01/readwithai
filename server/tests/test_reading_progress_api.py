"""Real authenticated routes, session loop, and SQLite; external models are disabled."""

from unittest.mock import AsyncMock, Mock

import pytest
from fastapi.testclient import TestClient

from app import auth, database, models
from app.config import Settings
from app.reading_progress import latest_checkpoint


@pytest.fixture
def application(test_db, monkeypatch):
    settings = Settings(openai_api_key="test", enable_audio_enhancement=False,
                        enable_realtime_tutoring=False, enable_asr_replay_recording=False)
    monkeypatch.setattr("app.config.get_settings", lambda: settings)
    monkeypatch.setattr("app.scoring.ScoringService", Mock)
    monkeypatch.setattr("app.scoring.get_settings", lambda: settings)
    monkeypatch.setattr("app.reading_session.get_azure_service", lambda: None)
    import app.main as main
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    return main.create_app


@pytest.fixture
def reader(application):
    user, token = auth.register_user("progress-reader", "test-only-password")
    story = models.create_user_story(user.id, "A short story", "cat dog sun", ["sun"])
    return user, token, story


def session_url(token: str, story_id: int, suffix: str = "") -> str:
    return f"/ws/session?story_id={story_id}&token={token}&progress_version=1{suffix}"


@pytest.mark.parametrize(("finished_hours", "qualified"), [(25, ["cat"]), (48, [])])
def test_delayed_review_api_checks_when_words_were_read_not_only_when_page_started(
    application, reader, monkeypatch, finished_hours, qualified,
):
    from datetime import datetime, timedelta, timezone
    from uuid import uuid4

    from app import reading_practice, reading_progress
    from app.stories import get_story

    user, token, story = reader
    anchor = datetime(2026, 9, 7, 12, tzinfo=timezone.utc)
    now = [anchor]
    monkeypatch.setattr(reading_practice, "_now", lambda: now[0])
    monkeypatch.setattr(reading_progress, "utc_now", lambda: now[0].isoformat())
    headers = {"Authorization": f"Bearer {token}"}
    with TestClient(application()) as client:
        with client.websocket_connect(session_url(token, story.id)) as socket:
            socket.receive_json()
            start(socket)
            advance(socket, 0)
            socket.send_json({"type": "end_session"})
        retry = client.post("/users/me/practice", headers=headers, json={
            "words": ["cat"], "stage": "retry", "request_id": str(uuid4()),
        })
        assert retry.status_code == 200
        with client.websocket_connect(session_url(token, retry.json()["story_id"])) as socket:
            socket.receive_json()
            start(socket)
            advance(socket, 0)
            socket.send_json({"type": "end_session"})
        now[0] = anchor + timedelta(hours=24)
        later = client.post("/users/me/practice", headers=headers, json={
            "words": ["cat"], "stage": "day1", "request_id": str(uuid4()),
        })
        assert later.status_code == 200
        lease = reading_progress.acquire_attempt(
            user.id, get_story(str(later.json()["story_id"])), "recognition-fixture",
        )
        reading_progress.renew_attempt(lease, started=True)
        now[0] = anchor + timedelta(hours=finished_hours)
        # Deterministic recognition evidence; this checks timing and persistence, not ASR accuracy.
        reading_progress.record_outcome(lease, event_id=str(uuid4()), word_index=0, kind="independent")
        reading_progress.release_attempt(lease)
        response = client.patch(
            f"/users/me/reading-attempts/{lease.checkpoint.attempt_id}/parent-observation",
            headers=headers, json={"caregiver_support": "none"},
        )
        assert response.status_code == 200
        assert response.json()["practice"]["independent_delayed_words"] == qualified
        assert response.json()["counts"] == {"independent": 1}
        assert models.get_known_words(user.id) == []


def test_empty_library_starts_without_models_and_preferences_survive_restart(application, reader, monkeypatch):
    from app import story_generator
    user, token, _ = reader
    headers = {"Authorization": f"Bearer {token}"}
    generate = AsyncMock(side_effect=AssertionError("Starter must be model-free"))
    monkeypatch.setattr(story_generator, "generate_story", generate)
    with TestClient(application()) as client:
        assert client.get("/users/me/reading-preferences", headers=headers).json()["preferences"]["configured"] is False
        chosen = {"comfort": "words", "practice_skill": "short_vowels", "topic": "outdoors"}
        assert client.put("/users/me/reading-preferences", headers=headers, json=chosen).status_code == 200
        starter = client.post("/users/me/stories/starter", headers=headers, json={})
        assert starter.status_code == 200
        result = starter.json()
        assert result["content"] == "The bug is on a log. The log is in the sun."
        assert result["learning_plan"]["plan"]["familiar_words"] == []
        assert result["learning_plan"]["plan"]["skill_id"] == "short_vowels"
        assert result["learning_plan"]["content_source"] == "starter"
        assert models.get_known_words(user.id) == []
        assert client.get("/users/me/reading-progress", headers=headers).json()["outcomes"] == {}
    with TestClient(application()) as restarted:
        saved = restarted.get("/users/me/reading-preferences", headers=headers).json()["preferences"]
        assert {key: saved[key] for key in chosen} == chosen
        assert restarted.get(f"/users/me/stories/{result['story_id']}", headers=headers).json()["learning_plan"] == result["learning_plan"]
    generate.assert_not_awaited()


def test_invalid_generated_text_falls_back_without_changing_skill_or_school_knowledge(application, reader, monkeypatch):
    from app import main, story_generator
    user, token, _ = reader
    headers = {"Authorization": f"Bearer {token}"}
    generate = AsyncMock(return_value=story_generator.GeneratedStory("Wrong", "A spaceship circled Neptune.", []))
    media = AsyncMock()
    monkeypatch.setattr(story_generator, "generate_story", generate)
    monkeypatch.setattr(main, "auto_generate_story_media", media)
    with TestClient(application()) as client:
        client.post("/users/me/known-words", headers=headers, json={"words": ["dinosaur"], "learning_context": "school"})
        client.put("/users/me/reading-preferences", headers=headers, json={"comfort": "not_sure", "practice_skill": "short_a", "topic": "home"})
        response = client.post("/users/me/stories/generate", headers=headers, json={"topic": "outdoors"})
        assert response.status_code == 200
        result = response.json()
        assert "spaceship" not in result["content"]
        assert result["learning_plan"]["content_source"] == "fallback"
        assert result["learning_plan"]["plan"]["skill_id"] == "short_a"
        assert result["learning_plan"]["plan"]["topic"] == "outdoors"
        assert result["learning_plan"]["plan"]["familiar_words"] == ["dinosaur"]
        assert result["learning_plan"]["plan"]["review_status"] == "awaiting_educator_review"
        assert generate.await_args.kwargs["max_retries"] == 2
        assert models.get_known_words(user.id) == ["dinosaur"]
        with database.get_db() as conn:
            assert conn.execute("SELECT COUNT(*) FROM story_learning_plans").fetchone()[0] == 1
            assert conn.execute("SELECT COUNT(*) FROM reading_attempts").fetchone()[0] == 0
    media.assert_not_awaited()


def test_unsupported_topic_or_too_small_starter_budget_creates_nothing(application, reader):
    _, token, _ = reader
    headers = {"Authorization": f"Bearer {token}"}
    with TestClient(application()) as client:
        assert client.post("/users/me/stories/starter", headers=headers, json={"topic": "invented"}).status_code == 422
        assert client.post("/users/me/stories/starter", headers=headers, json={"max_new_words": 1}).status_code == 422
    with database.get_db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM story_learning_plans").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM user_stories").fetchone()[0] == 1


def start(socket):
    socket.send_json({"type": "start_recording"})
    message = socket.receive_json()
    assert message["type"] == "checkpoint"
    assert message["checkpoint"]["started"] is True


def advance(socket, index: int):
    socket.send_json({"type": "manual_advance", "currentIndex": index})
    message = socket.receive_json()
    assert message["type"] == "manual_progress"
    return message


def test_resume_survives_application_restart_and_duplicate_manual_ack(application, reader):
    user, token, story = reader
    with TestClient(application()) as client:
        with client.websocket_connect(session_url(token, story.id)) as socket:
            initial = socket.receive_json()
            assert initial["story_content"] == story.content
            start(socket)
            saved = advance(socket, 0)
            duplicate = advance(socket, 0)
            assert saved["checkpoint"] == duplicate["checkpoint"]
            assert duplicate["advanced"] is False
            # The acknowledgement cannot precede its database commit.
            assert latest_checkpoint(user.id, str(story.id)).to_dict() == saved["checkpoint"]
            socket.send_json({"type": "end_session"})
    with TestClient(application()) as restarted:
        with restarted.websocket_connect(session_url(token, story.id)) as socket:
            resumed = socket.receive_json()
            assert resumed["checkpoint"] == saved["checkpoint"]
            paused = advance(socket, 1)
            assert paused["advanced"] is False
            assert paused["currentIndex"] == 1
            socket.send_json({"type": "end_session"})
        response = restarted.get("/users/me/reading-progress", headers={"Authorization": f"Bearer {token}"}).json()
        assert response["outcomes"] == {"manual": 1}
        assert response["completed_attempts"] == 0


def test_completion_is_durable_idempotent_and_rereads_preserve_history(application, reader):
    user, token, story = reader
    headers = {"Authorization": f"Bearer {token}"}
    with TestClient(application()) as client:
        assert client.post(f"/users/me/stories/{story.id}/complete", headers=headers, json={}).status_code == 409
        with client.websocket_connect(session_url(token, story.id)) as socket:
            socket.receive_json()
            start(socket)
            for index in range(3):
                saved = advance(socket, index)
            assert saved["checkpoint"]["complete"] is True
            assert models.get_user_story(story.id).completed is True
            socket.send_json({"type": "end_session"})
        for _ in range(2):
            response = client.post(f"/users/me/stories/{story.id}/complete", headers=headers,
                                   json={"attempt_id": saved["checkpoint"]["attempt_id"]})
            assert response.json() == {"success": True, "words_added": 0}
        with client.websocket_connect(session_url(token, story.id, "&reread=true&start_request_id=test-reread")) as socket:
            fresh = socket.receive_json()["checkpoint"]
            assert fresh["attempt_id"] != saved["checkpoint"]["attempt_id"]
            assert fresh["current_index"] == 0
            assert fresh["complete"] is False
            socket.send_json({"type": "end_session"})
        summary = client.get("/users/me/reading-progress", headers=headers).json()
        assert summary["completed_attempts"] == 1
        assert summary["outcomes"] == {"manual": 3}
        assert models.get_known_words(user.id) == []


def test_other_learner_cannot_open_owned_story_over_http_or_websocket(application, reader):
    _, _, story = reader
    _, other_token = auth.register_user("other-progress-reader", "test-only-password")
    with TestClient(application()) as client:
        assert client.get(f"/users/me/reading-progress/{story.id}",
                          headers={"Authorization": f"Bearer {other_token}"}).status_code == 404
        with client.websocket_connect(session_url(other_token, story.id)) as socket:
            assert socket.receive_json()["type"] == "error"
            assert socket.receive()["code"] == 4404
        with client.websocket_connect(f"/ws/session?story_id={story.id}") as socket:
            assert socket.receive_json()["type"] == "error"
            assert socket.receive()["code"] == 4404


def test_practice_summary_and_parent_observations_are_owned_and_empty_saves_create_nothing(application, reader):
    import uuid

    user, token, story = reader
    other, other_token = auth.register_user("other-practice-reader", "test-only-password")
    own_headers = {"Authorization": f"Bearer {token}"}
    other_headers = {"Authorization": f"Bearer {other_token}"}
    with TestClient(application()) as client:
        with client.websocket_connect(session_url(token, story.id)) as socket:
            checkpoint = socket.receive_json()["checkpoint"]
            start(socket)
            for index in range(3):
                advance(socket, index)
            socket.send_json({"type": "end_session"})
        summary_url = f"/users/me/reading-attempts/{checkpoint['attempt_id']}/learning-summary"
        observation_url = f"/users/me/reading-attempts/{checkpoint['attempt_id']}/parent-observation"
        assert client.get(summary_url, headers=own_headers).json()["counts"] == {"manual": 3}
        assert client.get(summary_url, headers=other_headers).status_code == 404
        assert client.patch(observation_url, headers=other_headers, json={"caregiver_support": "none"}).status_code == 404
        assert client.patch(observation_url, headers=own_headers, json={}).status_code == 409
        assert client.patch(observation_url, headers=own_headers, json={"comprehension": "mastered"}).status_code == 422
        assert client.get("/users/me/practice", headers=other_headers).json()["items"] == []
        assert client.post("/users/me/practice", headers=other_headers, json={
            "words": ["cat"], "stage": "retry", "request_id": str(uuid.uuid4()),
        }).status_code == 409
    with database.get_db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM reading_parent_observations").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM reading_practice_rounds").fetchone()[0] == 0
    assert models.get_user_stories(other.id) == []
    assert latest_checkpoint(user.id, str(story.id)).complete is True


def test_failed_sqlite_write_closes_session_without_a_success_ack(application, reader):
    user, token, story = reader
    with TestClient(application()) as client:
        with client.websocket_connect(session_url(token, story.id)) as socket:
            initial = socket.receive_json()["checkpoint"]
            start(socket)
            with database.get_db() as conn:
                conn.execute("""CREATE TRIGGER fail_save BEFORE UPDATE OF current_index ON reading_attempts
                    BEGIN SELECT RAISE(ABORT, 'injected disk failure'); END""")
            socket.send_json({"type": "manual_advance", "currentIndex": 0})
            failure = socket.receive_json()
            assert failure["type"] == "error"
            assert failure["code"] == "save_failed"
            assert failure["checkpoint"]["current_index"] == 0
            assert socket.receive()["code"] == 4409
        assert latest_checkpoint(user.id, str(story.id)).current_index == 0
        response = client.get(f"/users/me/reading-attempts/{initial['attempt_id']}",
                              headers={"Authorization": f"Bearer {token}"})
        assert response.json() == {"events": []}


def test_competing_tab_requires_explicit_takeover_and_cannot_write_after_it(application, reader):
    _, token, story = reader
    with TestClient(application()) as client:
        with client.websocket_connect(session_url(token, story.id)) as original:
            first = original.receive_json()["checkpoint"]
            start(original)
            advance(original, 0)
            with client.websocket_connect(session_url(token, story.id)) as other:
                assert other.receive_json()["code"] == "session_in_use"
                assert other.receive()["code"] == 4409
            with client.websocket_connect(session_url(token, story.id, "&take_over=true")) as other:
                resumed = other.receive_json()["checkpoint"]
                assert resumed["attempt_id"] == first["attempt_id"]
                assert resumed["current_index"] == 1
                original.send_json({"type": "manual_advance", "currentIndex": 1})
                assert original.receive_json()["code"] == "attempt_replaced"
                assert original.receive()["code"] == 4409
                start(other)
                assert advance(other, 1)["currentIndex"] == 2
                other.send_json({"type": "end_session"})


def test_content_revision_requires_new_attempt_without_erasing_old_words(application, reader):
    user, token, story = reader
    with TestClient(application()) as client:
        with client.websocket_connect(session_url(token, story.id)) as socket:
            first = socket.receive_json()["checkpoint"]
            start(socket)
            advance(socket, 0)
            socket.send_json({"type": "end_session"})
        with database.get_db() as conn:
            conn.execute("UPDATE user_stories SET content = ? WHERE id = ?", ("sun dog cat", story.id))
        with client.websocket_connect(session_url(token, story.id)) as socket:
            assert socket.receive_json()["code"] == "story_changed"
            assert socket.receive()["code"] == 4409
        with client.websocket_connect(session_url(token, story.id, "&reread=true&start_request_id=updated-text")) as socket:
            updated = socket.receive_json()
            assert updated["story_content"] == "sun dog cat"
            assert updated["checkpoint"]["current_index"] == 0
            assert updated["checkpoint"]["story_version"] != first["story_version"]
            socket.send_json({"type": "end_session"})
        with database.get_db() as conn:
            assert conn.execute("SELECT word FROM reading_outcomes WHERE attempt_id = ?", (first["attempt_id"],)).fetchone()[0] == "cat"
        assert latest_checkpoint(user.id, str(story.id)).current_index == 0


def test_school_import_survives_restart_without_creating_reading_or_mastery(application, reader):
    user, token, _ = reader
    headers = {"Authorization": f"Bearer {token}"}
    with TestClient(application()) as client:
        response = client.post("/users/me/known-words", headers=headers, json={
            "words": ["School", "dinosaur", "school"], "source": "dashboard_manual",
            "learning_context": "school", "learning_status": "known", "learned_on": "2026-09-01",
        })
        assert response.json() == {"success": True, "count": 2}
        overlap = client.post("/users/me/known-words", headers=headers, json={
            "words": ["school", "cat"], "source": "dashboard_ocr", "learning_context": "school",
        })
        assert overlap.json() == {"success": True, "count": 1}
    with TestClient(application()) as restarted:
        library = restarted.get("/users/me/word-library", headers=headers).json()
        assert library["familiar_count"] == 3
        assert library["parent_known_count"] == 3
        assert library["app_independent_word_count"] == 0
        school = next(entry for entry in library["entries"] if entry["word"] == "school")
        assert school["parent_report"]["context"] == "school"
        assert school["parent_report"]["learned_on"] == "2026-09-01"
        assert school["parent_report"]["entry_method"] == "dashboard_manual"
        assert all(entry["app_observations"] == {} for entry in library["entries"])
        assert restarted.get("/users/me/reading-progress", headers=headers).json() == {
            "stories": [], "completed_attempts": 0, "outcomes": {},
        }
        assert models.get_known_words(user.id) == ["cat", "dinosaur", "school"]


def test_parent_correction_and_removal_preserve_independent_and_uncertain_app_evidence(application, reader):
    from app.reading_progress import acquire_attempt, record_outcome, release_attempt
    from app.stories import get_story
    user, token, story = reader
    headers = {"Authorization": f"Bearer {token}"}
    models.add_known_words(user.id, ["cat", "dog"], "dashboard_manual")
    lease = acquire_attempt(user.id, get_story(str(story.id)), "observation-fixture")
    record_outcome(lease, event_id="unclear-cat", word_index=0, kind="unscorable")
    record_outcome(lease, event_id="read-cat", word_index=0, kind="independent")
    release_attempt(lease)
    with TestClient(application()) as client:
        library = client.get("/users/me/word-library", headers=headers).json()
        assert library["familiar_count"] == 2  # Cat has two sources, counted once.
        assert library["entries"][0]["parent_report"]["status"] == "known"
        assert client.patch("/users/me/known-words/dog", headers=headers, json={
            "learning_status": "learning", "learning_context": "home", "learned_on": None,
        }).json() == {"success": True}
        assert models.get_known_words(user.id) == ["cat"]
        assert client.delete("/users/me/known-words/cat", headers=headers).json() == {"success": True}
        library = client.get("/users/me/word-library", headers=headers).json()
        assert library["familiar_count"] == 1
        assert library["parent_known_count"] == 0
        assert library["app_independent_word_count"] == 1
        cat = library["entries"][0]
        assert cat["word"] == "cat"
        assert cat["parent_report"] is None
        assert cat["app_observations"] == {"independent": 1, "unscorable": 1}
        assert library["entries"][1]["parent_report"]["context"] == "home"


def test_legacy_migration_preserves_report_without_inventing_school_context(application, reader):
    user, token, _ = reader
    models.add_known_words(user.id, ["school"], "onboarding")
    database.init_database()
    database.init_database()
    with TestClient(application()) as client:
        report = client.get("/users/me/word-library", headers={"Authorization": f"Bearer {token}"}).json()["entries"][0]
        assert report["parent_report"]["status"] == "known"
        assert report["parent_report"]["context"] == "unspecified"
        assert report["parent_report"]["learned_on"] is None
        assert report["app_observations"] == {}


def test_school_known_words_reach_the_next_generation_without_a_retest(application, reader, monkeypatch):
    from app.story_generator import GeneratedStory
    generator = AsyncMock(return_value=GeneratedStory(title="At school", content="school dinosaur", new_words=[]))
    monkeypatch.setattr("app.story_generator.generate_story", generator)
    monkeypatch.setattr("app.main.auto_generate_story_media", AsyncMock())
    _, token, _ = reader
    headers = {"Authorization": f"Bearer {token}"}
    with TestClient(application()) as client:
        client.post("/users/me/known-words", headers=headers, json={
            "words": ["school", "dinosaur"], "learning_context": "school", "learning_status": "known",
        })
        client.post("/users/me/known-words", headers=headers, json={
            "words": ["elephant"], "learning_context": "school", "learning_status": "learning",
        })
        response = client.post("/users/me/stories/generate", headers=headers, json={})
        assert response.status_code == 200
        assert generator.await_args.kwargs["known_words"] == ["dinosaur", "school"]
        assert client.get("/users/me/reading-progress", headers=headers).json()["outcomes"] == {}
