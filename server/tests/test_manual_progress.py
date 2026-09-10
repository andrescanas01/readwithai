"""Exercise manual controls through the session loop with deterministic ASR results."""

import asyncio
import base64
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, replace
from typing import Any
from unittest.mock import AsyncMock, Mock

import pytest
import pytest_asyncio
import torch
from fastapi import WebSocketDisconnect

from app.config import Settings
from app.reading_session import ReadingSession, TutorBrainMode
from app.scoring import StreamingScorer
from app.stories import Story
from app.tutor import TutorAgent
from app.tutor_controller import ResponseWindow, create_phonics_episode


class SessionSocket:
    def __init__(self) -> None:
        self.incoming: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self.outgoing: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self.closed = False

    async def receive_json(self) -> dict[str, Any]:
        message = await self.incoming.get()
        if message["type"] == "disconnect":
            raise WebSocketDisconnect()
        return message

    async def send_json(self, message: dict[str, Any]) -> None:
        self.outgoing.put_nowait(message)

    async def close(self, code: int = 1000) -> None:
        self.closed = True
        self.incoming.put_nowait({"type": "disconnect"})

    def send(self, msg_type: str, **payload: Any) -> None:
        self.incoming.put_nowait({"type": msg_type, **payload})

    async def receive(self) -> dict[str, Any]:
        return await asyncio.wait_for(self.outgoing.get(), timeout=1)


@dataclass
class Recognition:
    audio: torch.Tensor
    end_sample: int
    result: asyncio.Future[tuple[str, list[tuple[str, int]]]]

    def finish(self, word: str) -> None:
        self.result.set_result((word, [(word, self.end_sample)]))


@dataclass
class SessionHarness:
    session: ReadingSession
    socket: SessionSocket
    recognitions: asyncio.Queue[Recognition]
    task: asyncio.Task[None]

    async def recognition(self) -> Recognition:
        return await asyncio.wait_for(self.recognitions.get(), timeout=1)


def pcm(sample: int) -> str:
    return base64.b64encode(sample.to_bytes(2, "little", signed=True) * 8000).decode()


@pytest_asyncio.fixture
async def harness(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[SessionHarness]:
    settings = Settings(openai_api_key="test", enable_audio_enhancement=False,
                        enable_realtime_tutoring=False, enable_asr_replay_recording=False)
    monkeypatch.setattr("app.scoring.ScoringService", Mock)
    monkeypatch.setattr("app.scoring.get_settings", lambda: settings)
    monkeypatch.setattr("app.reading_session.get_azure_service", lambda: None)
    scorer = StreamingScorer()
    recognitions: asyncio.Queue[Recognition] = asyncio.Queue()

    async def transcribe() -> tuple[str, list[tuple[str, int]]]:
        result = asyncio.get_running_loop().create_future()
        recognitions.put_nowait(Recognition(scorer.buffer.clone(), scorer.total_samples_received, result))
        return await result

    monkeypatch.setattr(scorer, "get_transcript_data_async", transcribe)
    socket = SessionSocket()
    session = ReadingSession(
        websocket=socket,
        story=Story("manual-test", "Test story", "test", "cat dog sun"),
        session_id="manual-test",
        settings=settings,
        tutor_agent=Mock(spec=TutorAgent),
        child_age=None,
        scorer=scorer,
    )
    task = asyncio.create_task(session.run())
    assert (await socket.receive())["type"] == "session_config"
    yield SessionHarness(session, socket, recognitions, task)
    socket.send("end_session")
    await asyncio.wait_for(task, timeout=1)


@pytest.mark.asyncio
async def test_manual_steps_are_bounded_idempotent_and_not_asr_successes(harness: SessionHarness) -> None:
    socket, state = harness.socket, harness.session._session_state
    socket.send("manual_advance", currentIndex=0)
    assert await socket.receive() == {
        "type": "manual_progress", "currentIndex": 0, "complete": False, "advanced": False,
    }
    socket.send("start_recording")
    for index in range(3):
        socket.send("manual_advance", currentIndex=index)
        assert await socket.receive() == {
            "type": "manual_progress", "currentIndex": index + 1,
            "complete": index == 2, "advanced": True,
        }
        socket.send("manual_advance", currentIndex=index)
        assert (await socket.receive())["advanced"] is False
    socket.send("manual_advance", currentIndex=3)
    assert await socket.receive() == {
        "type": "manual_progress", "currentIndex": 3, "complete": True, "advanced": False,
    }
    assert state.word_attempts == {}
    assert state.expected_word() == ""
    assert harness.recognitions.empty()
    assert socket.outgoing.empty()


@pytest.mark.asyncio
async def test_help_request_uses_existing_tutor_without_counting_a_reading_error(harness: SessionHarness) -> None:
    session, socket = harness.session, harness.socket
    delivered = asyncio.Event()
    observed: list[dict[str, Any]] = []

    async def tutor(params: dict[str, Any], insights: Any) -> None:
        observed.append(params)
        delivered.set()

    session._run_tutor_decision = tutor
    socket.send("start_recording")
    socket.send("request_help", currentIndex=0)
    await asyncio.wait_for(delivered.wait(), timeout=1)
    assert observed[0]["word"] == "cat"
    assert observed[0]["transcript"] == "(Help requested)"
    assert observed[0]["attempts"] == 0
    assert session._session_state.current_index == 0
    assert session._session_state.word_attempts == {}
    assert harness.recognitions.empty()


@pytest.mark.asyncio
async def test_paused_help_and_help_for_an_old_word_do_not_invoke_the_tutor(harness: SessionHarness) -> None:
    session = harness.session
    session._run_tutor_decision = AsyncMock()
    await session._handle_message({"type": "request_help", "currentIndex": 0})
    await session._hesitation_task
    session._run_tutor_decision.assert_not_awaited()
    await session._handle_message({"type": "start_recording"})
    await session._handle_message({"type": "request_help", "currentIndex": 9})
    session._run_tutor_decision.assert_not_awaited()
    assert session._session_state.current_index == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("index", [None, True, False, -1, 99, "0", 0.0])
async def test_invalid_manual_positions_do_not_move_the_reader(harness: SessionHarness, index: Any) -> None:
    harness.socket.send("start_recording")
    harness.socket.send("manual_advance", currentIndex=index)
    assert await harness.socket.receive() == {
        "type": "manual_progress", "currentIndex": 0, "complete": False, "advanced": False,
    }


@pytest.mark.asyncio
async def test_manual_advance_during_inference_discards_old_audio_and_hears_next_word(harness: SessionHarness) -> None:
    socket, session = harness.socket, harness.session
    socket.send("start_recording")
    socket.send("audio_chunk", data=pcm(1000))
    old = await harness.recognition()
    socket.send("audio_chunk", data=pcm(2000))
    socket.send("manual_advance", currentIndex=0)
    assert (await socket.receive())["currentIndex"] == 1
    assert not old.result.done()
    assert session._scorer.buffer.numel() == 0
    assert session._scorer.committed_sample_position == 16000
    assert session._scorer.processed_sample_position == 16000
    assert session._scorer.word_attempt_start_position == 16000

    socket.send("audio_chunk", data=pcm(3000))
    old.finish("dog")
    fresh = await harness.recognition()
    assert torch.all(fresh.audio == 3000 / 32768)
    assert fresh.audio.shape == (1, 8000)
    assert session._session_state.current_index == 1
    assert session._session_state.word_attempts == {}
    assert socket.outgoing.empty()

    fresh.finish("dog")
    assert await socket.receive() == {"type": "transcription_update", "text": "dog"}
    assert await socket.receive() == {
        "type": "transcription", "word": "dog", "expected": "dog", "correct": True,
        "similarity": 1.0, "currentIndex": 2, "complete": False, "celebrate": True,
    }
    assert session._is_recording is True


@pytest.mark.asyncio
async def test_asr_winning_the_race_does_not_make_a_stale_key_skip_an_extra_word(harness: SessionHarness) -> None:
    harness.socket.send("start_recording")
    harness.socket.send("audio_chunk", data=pcm(1000))
    (await harness.recognition()).finish("cat")
    assert (await harness.socket.receive())["type"] == "transcription_update"
    assert (await harness.socket.receive())["currentIndex"] == 1
    harness.socket.send("manual_advance", currentIndex=0)
    assert await harness.socket.receive() == {
        "type": "manual_progress", "currentIndex": 1, "complete": False, "advanced": False,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("help_given,expected_kind", [(False, "independent"), (True, "assisted")])
async def test_recognized_word_is_saved_before_ack_with_its_assistance_provenance(
    harness: SessionHarness, sample_user, help_given: bool, expected_kind: str,
) -> None:
    from app.reading_progress import acquire_attempt, attempt_events, latest_checkpoint, record_outcome
    session, socket = harness.session, harness.socket
    lease = acquire_attempt(sample_user.id, session._story, "model-free-observation")
    session._progress_lease = lease
    session._progress_checkpoint = lease.checkpoint
    if help_given:
        session._progress_checkpoint = record_outcome(lease, event_id="prior-help", word_index=0, kind="help")
    socket.send("start_recording")
    assert (await socket.receive())["type"] == "checkpoint"
    socket.send("audio_chunk", data=pcm(1000))
    (await harness.recognition()).finish("cat")
    assert (await socket.receive())["type"] == "transcription_update"
    acknowledged = await socket.receive()
    assert acknowledged["type"] == "transcription"
    assert acknowledged["currentIndex"] == 1
    assert latest_checkpoint(sample_user.id, session._story.id).to_dict() == acknowledged["checkpoint"]
    events = attempt_events(sample_user.id, lease.checkpoint.attempt_id)
    assert events[-1]["word"] == "cat"
    assert events[-1]["kind"] == expected_kind
    assert len(events) == (2 if help_given else 1)


@pytest.mark.asyncio
async def test_manual_advance_cancels_old_coaching_and_preserves_echo_suppression(harness: SessionHarness) -> None:
    socket, session = harness.socket, harness.session
    cancelled = asyncio.Event()

    async def old_tutor() -> None:
        try:
            await asyncio.Future()
        except asyncio.CancelledError:
            cancelled.set()

    session._tutor_task = asyncio.create_task(old_tutor())
    await asyncio.sleep(0)
    session._session_state.register_attempt("wrong")
    session._word_start_time = time.time() - 60
    session._active_episode = create_phonics_episode(word_index=0, expected_word="cat")
    session._tutor_memory.response_window = ResponseWindow(
        tool_name="cue_visual_attention", word_index=0, expected_word="cat",
        expected_response_type="word_repeat", expected_targets=["cat"],
    )
    socket.send("start_recording")
    socket.send("tutor_playback", playing=True)
    socket.send("manual_advance", currentIndex=0)
    assert (await socket.receive())["advanced"] is True
    await asyncio.wait_for(cancelled.wait(), timeout=1)
    assert session._active_episode is None
    assert session._tutor_memory.response_window is None
    assert session._session_state.word_attempts == {0: 1}
    assert session._session_state.get_attempts_for_current() == 0
    assert session._session_state._last_incorrect_word is None
    assert time.time() - session._word_start_time < 1
    assert session._is_tutor_speaking is True
    socket.send("audio_chunk", data=pcm(1000))
    socket.send("tutor_playback", playing=False)
    socket.send("audio_chunk", data=pcm(2000))
    fresh = await harness.recognition()
    assert torch.all(fresh.audio == 2000 / 32768)
    assert fresh.audio.shape == (1, 8000)


@pytest.mark.asyncio
async def test_late_realtime_success_cannot_advance_after_manual_step(harness: SessionHarness) -> None:
    session, socket = harness.session, harness.socket
    session._brain_mode = TutorBrainMode.REALTIME
    manager = Mock(is_active=True, end_session=AsyncMock())
    session._realtime_manager = manager
    socket.send("start_recording")
    socket.send("manual_advance", currentIndex=0)
    assert (await socket.receive())["currentIndex"] == 1
    await asyncio.wait_for(session._realtime_stop_task, timeout=1)
    manager.end_session.assert_awaited_once_with("manual")
    manager.is_active = False
    await session._on_realtime_end(True, "word_correct", "tutor_tool")
    assert await socket.receive() == {
        "type": "realtime_mode_end", "success": False, "reason": "manual", "success_source": "none",
    }
    assert session._session_state.current_index == 1
    assert socket.outgoing.empty()


@pytest.mark.asyncio
async def test_realtime_cleanup_does_not_block_the_next_manual_step(harness: SessionHarness) -> None:
    session, socket = harness.session, harness.socket
    cleanup_started, cleanup_finished = asyncio.Event(), asyncio.Event()

    async def slow_cleanup(reason: str) -> None:
        cleanup_started.set()
        await cleanup_finished.wait()

    manager = Mock(is_active=True, end_session=AsyncMock(side_effect=slow_cleanup))
    session._realtime_manager = manager
    socket.send("start_recording")
    socket.send("manual_advance", currentIndex=0)
    assert (await socket.receive())["currentIndex"] == 1
    await asyncio.wait_for(cleanup_started.wait(), timeout=1)
    socket.send("manual_advance", currentIndex=1)
    assert (await socket.receive())["currentIndex"] == 2
    assert manager.end_session.await_count == 1
    manager.is_active = False
    cleanup_finished.set()


@pytest.mark.asyncio
async def test_manual_advance_closes_browser_realtime_and_ignores_late_tools(harness: SessionHarness) -> None:
    session, socket = harness.session, harness.socket
    session._settings = replace(session._settings, realtime_client_side=True)
    session._client_realtime_active = True
    session._client_realtime_end_handled = False
    session._brain_mode = TutorBrainMode.REALTIME
    socket.send("start_recording")
    socket.send("manual_advance", currentIndex=0)
    assert (await socket.receive())["currentIndex"] == 1
    assert await socket.receive() == {"type": "client_realtime_interrupt", "reason": "manual"}
    socket.send("client_realtime_tool", name="cue_visual_attention", args={"style": "pulse"})
    socket.send("client_realtime_end", success=True, reason="word_correct", success_source="tutor_tool", metrics={})
    assert await socket.receive() == {
        "type": "realtime_mode_end", "success": False, "reason": "manual", "success_source": "none",
    }
    assert session._session_state.current_index == 1
    assert session._client_realtime_active is False
    assert session._client_realtime_stop_task is None
    assert socket.outgoing.empty()


@pytest.mark.asyncio
async def test_recording_stop_and_disconnect_discard_pending_recognition(harness: SessionHarness) -> None:
    socket = harness.socket
    socket.send("start_recording")
    socket.send("audio_chunk", data=pcm(1000))
    old = await harness.recognition()
    socket.send("stop_recording")
    socket.send("manual_advance", currentIndex=0)
    assert (await socket.receive())["advanced"] is False
    old.finish("cat")
    await asyncio.wait_for(harness.session._audio_task, timeout=1)
    assert harness.session._session_state.current_index == 0
    assert socket.outgoing.empty()
    socket.send("start_recording")
    socket.send("audio_chunk", data=pcm(2000))
    pending = await harness.recognition()
    socket.send("disconnect")
    await asyncio.wait_for(harness.task, timeout=1)
    assert pending.result.cancelled()
    assert harness.session._audio_task.done()
