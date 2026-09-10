import asyncio
import base64
import json
import logging

import pytest

from app.asr_replay import AsrReplayRecorder
from app.config import Settings
from app.logging_utils import log_sanitized_exception
from app.reading_session import ReadingSession
from app.scoring import StreamingScorer, calculate_match_threshold
from app.stories import Story
from app.transcription import SessionState
from app.tutor_controller import ResponseWindow


class TestMatchThresholds:
    def test_short_high_frequency_words_do_not_get_progressive_forgiveness(self):
        assert calculate_match_threshold(expected_word="I", attempts=20, in_episode=True) == 0.75
        assert calculate_match_threshold(expected_word="the", attempts=20, in_episode=True) == 0.75

    def test_medium_words_have_conservative_floor(self):
        assert calculate_match_threshold(expected_word="park", attempts=20, in_episode=True) == 0.72

    def test_weak_short_match_is_rejected_even_after_many_attempts(self):
        scorer = object.__new__(StreamingScorer)
        match_idx, score = scorer.find_match([("ii", 100)], "I", attempts=20, in_episode=True)

        assert match_idx == -1
        assert score < calculate_match_threshold(expected_word="I", attempts=20, in_episode=True)

    def test_weak_medium_match_is_rejected_after_many_attempts(self):
        scorer = object.__new__(StreamingScorer)
        match_idx, score = scorer.find_match([("pa", 100)], "park", attempts=20, in_episode=True)

        assert match_idx == -1
        assert score < calculate_match_threshold(expected_word="park", attempts=20, in_episode=True)


class TestAttemptDebouncing:
    def test_similar_asr_variants_are_debounced_during_episode(self):
        state = SessionState(story_id="s", words=["park"])

        state.register_attempt("ppo", in_active_episode=True)
        state.register_attempt("ppor", in_active_episode=True)

        assert state.get_attempts_for_current() == 1

    def test_register_correct_match_preserves_asr_token_and_score(self):
        state = SessionState(story_id="s", words=["park"])

        result = state.register_correct_match("parke", 0.89)

        assert result.correct is True
        assert result.word == "parke"
        assert result.expected == "park"
        assert result.similarity == 0.89
        assert state.current_index == 1

    def test_normal_attempt_logs_do_not_contain_child_or_target_content(
        self,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        target = "private-target-fixture"
        utterance = "private-child-utterance-fixture"
        state = SessionState(story_id="s", words=[target])
        caplog.set_level(logging.DEBUG, logger="app.transcription")

        state.register_attempt(utterance, in_active_episode=True)

        assert target not in caplog.text
        assert utterance not in caplog.text


def test_response_window_logs_do_not_contain_child_or_target_content(
    caplog: pytest.LogCaptureFixture,
) -> None:
    target = "private-target-fixture"
    utterance = "private-child-utterance-fixture"
    window = ResponseWindow(
        tool_name="cue_visual_attention",
        word_index=4,
        expected_word=target,
        expected_response_type="word_repeat",
        expected_targets=[utterance],
    )
    caplog.set_level(logging.DEBUG, logger="app.tutor_controller")

    window.activate()
    assert window.matches(utterance) == (True, "exact")

    assert target not in caplog.text
    assert utterance not in caplog.text


def test_sanitized_exception_log_keeps_stack_without_provider_message(
    caplog: pytest.LogCaptureFixture,
) -> None:
    logger = logging.getLogger("tests.sanitized_exception")
    secret = "private-provider-echo-fixture"
    caplog.set_level(logging.ERROR, logger=logger.name)

    try:
        raise RuntimeError(secret)
    except RuntimeError as exc:
        log_sanitized_exception(logger, "Provider call failed", exc)

    assert "Provider call failed" in caplog.text
    assert "RuntimeError" in caplog.text
    assert "test_sanitized_exception_log_keeps_stack_without_provider_message" in caplog.text
    assert secret not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("failure_stage", ["receive", "handshake"])
async def test_reading_session_sanitizes_loop_failure_and_awaits_cleanup(
    caplog: pytest.LogCaptureFixture,
    failure_stage: str,
) -> None:
    private_error = "private-websocket-payload-fixture"

    class _WebSocket:
        def __init__(self) -> None:
            self.sent: list[dict[str, object]] = []
            self.closed = False

        async def send_json(self, payload: dict[str, object]) -> None:
            if failure_stage == "handshake" and payload["type"] == "session_config":
                raise RuntimeError(private_error)
            self.sent.append(payload)

        async def receive_json(self) -> dict[str, object]:
            raise RuntimeError(private_error)

        async def close(self) -> None:
            self.closed = True

    class _RealtimeManager:
        is_active = True

        def __init__(self) -> None:
            self.end_reasons: list[str] = []

        async def end_session(self, reason: str) -> None:
            self.end_reasons.append(reason)
            self.is_active = False

    task_finalized = asyncio.Event()

    async def _pending_tutor() -> None:
        try:
            await asyncio.Event().wait()
        finally:
            task_finalized.set()

    tutor_task = asyncio.create_task(_pending_tutor())
    await asyncio.sleep(0)
    websocket = _WebSocket()
    realtime = _RealtimeManager()
    session = object.__new__(ReadingSession)
    session._ws = websocket
    session._session_id = "opaque-session-fixture"
    session._story = Story("test-story", "Test", "test", "cat dog")
    session._settings = Settings(openai_api_key="fixture-key")
    session._azure_service = None
    session._realtime_manager = realtime
    session._tutor_task = tutor_task
    caplog.set_level(logging.ERROR, logger="app.reading_session")

    await session.run()

    assert tutor_task.done()
    assert task_finalized.is_set()
    assert realtime.end_reasons == ["session_cleanup"]
    assert websocket.closed is True
    assert private_error not in caplog.text
    assert "Sanitized traceback" in caplog.text


class TestAsrReplayRecorder:
    def test_records_audio_asr_and_decision_events(self, tmp_path):
        recorder = AsrReplayRecorder(session_id="test-session", base_dir=str(tmp_path))
        pcm = base64.b64encode(b"\x00\x00\x01\x00").decode("ascii")

        recorder.record_audio_chunk(
            pcm_base64=pcm,
            word_index=0,
            expected_word="park",
            total_samples_received=2,
        )
        recorder.record_asr_result(
            word_index=0,
            expected_word="park",
            transcript="pa",
            words_data=[("pa", 100)],
            filtered_candidates=[("pa", 100)],
            committed_sample_position=0,
            processed_sample_position=0,
            total_samples_received=2,
            buffer_seconds=0.1,
        )
        recorder.record_decision(
            word_index=0,
            expected_word="park",
            decision="attempt_counted",
            attempts=1,
            threshold=0.72,
            match_score=0.67,
            spoken_word="pa",
            spoken_abs_sample=100,
        )

        events = [json.loads(line) for line in recorder.path.read_text().splitlines()]

        assert [event["event"] for event in events] == ["audio_chunk", "asr_result", "decision"]
        assert events[0]["encoding"] == "pcm_s16le_base64"
        assert events[1]["filtered_candidates"] == [{"word": "pa", "abs_sample": 100}]
        assert events[2]["decision"] == "attempt_counted"
