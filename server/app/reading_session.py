"""Reading session manager — owns all state and logic for a single WebSocket reading session."""

from __future__ import annotations

import asyncio
import base64
import logging
import time
from enum import Enum
from typing import Any, Dict, List, Optional

from fastapi import WebSocket, WebSocketDisconnect

from .azure_pronunciation import get_azure_service, WordAssessment
from .config import Settings, get_settings
from .phoneme_tracker import PhonemeHistory
from .realtime import create_realtime_provider, TutoringContext
from .scoring import StreamingScorer
from .transcription import SessionState
from .tutor import TutorAgent
from .tutor_controller import (
    TutorSessionMemory,
    TutoringEpisode,
    create_phonics_episode,
    should_exit_episode,
)

logger = logging.getLogger(__name__)


# =========================================================================
# Helpers (no session state dependency)
# =========================================================================

class TutorBrainMode(Enum):
    """Which tutor brain is currently in control.

    The system has two tutor brains that share the same toolset:
    - REGULAR: Gemini LLM + ladder logic + TTS for voice
    - REALTIME: OpenAI Realtime API with native voice

    Only ONE brain can be active at a time. They share the same tools
    (cue_visual_attention, prompt_phonetic_sound, etc.) but use different
    decision-making and voice mechanisms.
    """
    REGULAR = "regular"      # LLM (Gemini) + TTS pipeline
    REALTIME = "realtime"    # OpenAI Realtime API


def _strip_punctuation(word: str) -> str:
    """Strip punctuation for comparison. Preserves apostrophes for contractions."""
    return "".join(c for c in word.lower() if c.isalnum() or c == "'")


async def _send_tutor_action(websocket: WebSocket, tutor_response: Any, episode: Optional[TutoringEpisode] = None) -> None:
    """Send tutor action to frontend with optional episode metadata."""
    message: Dict[str, Any] = {
        "type": "tutor_action",
        "action": tutor_response.type,
        "payload": tutor_response.payload,
    }
    if episode:
        message["episode"] = episode.to_protocol_dict()
    await websocket.send_json(message)


async def auto_generate_story_media(story_id: str, story: Any) -> None:
    """Auto-generate illustrations and animations for a story.

    Runs as a background task so it doesn't block the WebSocket session.
    """
    try:
        from .story_pages import split_story_into_pages
        from .illustration_generator import IllustrationGenerator
        from .animation_generator import AnimationGenerator
        from .media_storage import (
            save_illustration,
            save_animation,
            get_illustration_path,
            get_animation_path,
        )

        pages = split_story_into_pages(story.content)
        illustration_gen = IllustrationGenerator()
        animation_gen = AnimationGenerator()

        for page_data in pages:
            page_num = page_data["page_number"]
            page_text = page_data["text"]

            existing_path = get_illustration_path(story_id, page_num)
            if existing_path:
                logger.info(f"AUTO_MEDIA: Illustration already exists for {story_id} page {page_num}")
                if not get_animation_path(story_id, page_num):
                    with open(existing_path, "rb") as f:
                        img_bytes = f.read()
                    try:
                        video_bytes = await animation_gen.animate_illustration(img_bytes, page_text, 4)
                        if video_bytes:
                            save_animation(story_id, page_num, video_bytes)
                            logger.info(f"AUTO_MEDIA: Generated animation for {story_id} page {page_num}")
                    except Exception as e:
                        logger.error(f"AUTO_MEDIA: Animation failed for {story_id} page {page_num}: {e}")
                continue

            try:
                image_bytes = await illustration_gen.generate_illustration(
                    page_text=page_text,
                    story_title=story.title,
                )
                if image_bytes:
                    save_illustration(story_id, page_num, image_bytes)
                    logger.info(f"AUTO_MEDIA: Generated illustration for {story_id} page {page_num}")
                    try:
                        video_bytes = await animation_gen.animate_illustration(image_bytes, page_text, 4)
                        if video_bytes:
                            save_animation(story_id, page_num, video_bytes)
                            logger.info(f"AUTO_MEDIA: Generated animation for {story_id} page {page_num}")
                    except Exception as e:
                        logger.error(f"AUTO_MEDIA: Animation failed for {story_id} page {page_num}: {e}")
            except Exception as e:
                logger.error(f"AUTO_MEDIA: Illustration failed for {story_id} page {page_num}: {e}")

    except Exception as e:
        logger.error(f"AUTO_MEDIA: Failed to generate media for story {story_id}: {e}")


# =========================================================================
# ReadingSession
# =========================================================================

class ReadingSession:
    """Manages all state and logic for a single WebSocket reading session.

    Replaces the former closure-based handler in main.py. All mutable
    session state lives as instance attributes; all nested functions are
    now methods. The nonlocal keyword is no longer needed.
    """

    MIN_INTERVENTION_INTERVAL = 10.0  # Seconds between interventions (tuned from real-kid testing)

    def __init__(
        self,
        websocket: WebSocket,
        story: Any,
        session_id: str,
        settings: Settings,
        tutor_agent: TutorAgent,
        child_age: Optional[int],
    ) -> None:
        # Injected dependencies (immutable for session lifetime)
        self._ws = websocket
        self._story = story
        self._session_id = session_id
        self._settings = settings
        self._tutor_agent = tutor_agent
        self._child_age = child_age

        # Session state
        self._session_state = SessionState(story_id=story.id, words=story.words)
        self._scorer = StreamingScorer()
        self._azure_service = get_azure_service()
        self._tutor_memory = TutorSessionMemory()
        self._phoneme_history = PhonemeHistory()

        # Realtime provider (feature-flagged)
        self._realtime_manager = None
        if settings.enable_realtime_tutoring:
            self._realtime_manager = create_realtime_provider(settings)

        # Mutable control state
        self._brain_mode = TutorBrainMode.REGULAR
        self._is_tutor_speaking = False
        self._is_recording = False
        self._last_intervention_time = 0.0
        self._tutor_task: Optional[asyncio.Task] = None
        self._active_episode: Optional[TutoringEpisode] = None
        self._last_word_index: int = self._session_state.current_index
        self._word_start_time: float = time.time()

        # Mark initial word start for Azure audio isolation
        self._scorer.mark_word_start()

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    async def run(self) -> None:
        """Main session loop. Call this from the WebSocket route handler."""
        logger.info("Session %s started for story %s", self._session_id, self._story.id)

        # Send session config to frontend
        await self._ws.send_json({
            "type": "session_config",
            "realtime_tutoring_enabled": self._settings.enable_realtime_tutoring,
            "azure_pronunciation_enabled": self._settings.azure_pronunciation_enabled,
            "realtime_client_side": self._settings.realtime_client_side,
        })

        if self._azure_service:
            logger.info("Azure Pronunciation Assessment enabled for session %s", self._session_id)
        if self._realtime_manager:
            logger.info("Realtime Tutoring Mode enabled for session %s (provider: openai)", self._session_id)

        try:
            while True:
                try:
                    message = await asyncio.wait_for(self._ws.receive_json(), timeout=0.5)
                except asyncio.TimeoutError:
                    await self._check_hesitation()
                    continue

                should_break = await self._handle_message(message)
                if should_break:
                    break

        except WebSocketDisconnect:
            logger.info("Session %s disconnected", self._session_id)
        except Exception as e:
            logger.error(
                f"Error in session {self._session_id}: {type(e).__name__}: {str(e)}",
                exc_info=True,
            )
            try:
                await self._ws.send_json({"type": "error", "message": "An error occurred. Please try again."})
            except Exception:
                pass
            try:
                await self._ws.close()
            except Exception:
                pass
        finally:
            if self._tutor_task and not self._tutor_task.done():
                self._tutor_task.cancel()
            if self._realtime_manager and self._realtime_manager.is_active:
                try:
                    await self._realtime_manager.end_session("session_cleanup")
                except Exception:
                    pass

    # ------------------------------------------------------------------
    # Message dispatch
    # ------------------------------------------------------------------

    async def _handle_message(self, message: Dict[str, Any]) -> bool:
        """Dispatch a single WebSocket message. Returns True to break the loop."""
        msg_type = message.get("type")

        if msg_type == "start_recording":
            self._is_recording = True
            logger.info("Recording started")
            self._session_state.last_activity_time = time.time()
            self._is_tutor_speaking = False

        elif msg_type == "stop_recording":
            self._is_recording = False
            logger.info("Recording stopped")
            if self._tutor_task and not self._tutor_task.done():
                self._tutor_task.cancel()
            if self._brain_mode == TutorBrainMode.REALTIME and self._realtime_manager:
                await self._realtime_manager.end_session("recording_stopped")
                self._brain_mode = TutorBrainMode.REGULAR

        elif msg_type == "tutor_playback":
            playing = bool(message.get("playing", False))
            self._is_tutor_speaking = playing
            self._session_state.last_activity_time = time.time()
            if not playing and self._tutor_memory.response_window:
                self._tutor_memory.activate_response_window()
                logger.info("RESPONSE_WINDOW: Activated (tutor audio ended)")

        elif msg_type == "audio_chunk":
            await self._handle_audio_chunk(message)

        elif msg_type == "audio_commit":
            pass

        elif msg_type == "end_session":
            logger.info(f"Session {self._session_id}: End session requested")
            return True

        return False

    # ------------------------------------------------------------------
    # Hesitation detection (periodic timeout)
    # ------------------------------------------------------------------

    async def _check_hesitation(self) -> None:
        """Periodic check: detect if the child is stuck on a word."""
        if not (
            self._is_recording
            and not self._is_tutor_speaking
            and not self._session_state.complete
            and self._brain_mode == TutorBrainMode.REGULAR
        ):
            return

        elapsed = time.time() - self._session_state.last_activity_time
        time_since_last = time.time() - self._last_intervention_time

        if not (elapsed > 8.0 and time_since_last > self.MIN_INTERVENTION_INTERVAL):
            return

        # Grace period: don't trigger if just arrived at this word
        time_on_word = time.time() - self._word_start_time
        if time_on_word < 6.0:
            logger.debug(f"Hesitation detected but within grace period (time_on_word={time_on_word:.1f}s)")
            return

        logger.info(f"Hesitation detected (elapsed: {elapsed:.1f}s, time_on_word: {time_on_word:.1f}s)")
        self._last_intervention_time = time.time()

        expected = self._session_state.expected_word()
        attempts = self._session_state.get_attempts_for_current()

        logger.info(
            f"TUTOR INVOCATION (Hesitation): word_index={self._session_state.current_index}, "
            f"expected='{expected}', attempts={attempts}, "
            f"word_attempts_state={dict(self._session_state.word_attempts)}"
        )

        tutor_params = {
            "word": expected,
            "word_index": self._session_state.current_index,
            "correct": False,
            "attempts": attempts,
            "transcript": "(Silence/Hesitation)",
            "story_context": f"Reading story: {self._story.title}",
            "error_type": "Hesitation" if attempts == 0 else "Struggle",
        }

        # Azure insights if struggling
        azure_insights = None
        if attempts >= 2 and not (self._brain_mode == TutorBrainMode.REALTIME and self._settings.realtime_disable_azure):
            azure_insights = await self._get_azure_insights(expected)

            if azure_insights:
                self._phoneme_history.record_azure(expected, azure_insights)

            # Episode management
            if not self._active_episode or self._active_episode.word_index != self._session_state.current_index:
                self._active_episode = create_phonics_episode(
                    word_index=self._session_state.current_index,
                    expected_word=expected,
                    azure_insights=azure_insights,
                )
            elif self._active_episode and azure_insights:
                should_exit, exit_reason = should_exit_episode(
                    self._active_episode, word_correct=False, azure_current=azure_insights,
                )
                if should_exit and "azure" in exit_reason.lower():
                    logger.info(f"EPISODE {self._active_episode.episode_id}: exit due to {exit_reason}")
                    self._active_episode.azure_final = azure_insights
                    self._active_episode = None
                    await self._ws.send_json({
                        "type": "tutor_action",
                        "action": "celebrate_improvement",
                        "payload": {
                            "message": "Great job! You're getting better at that sound!",
                            "reason": exit_reason,
                        },
                    })

        # Try realtime mode for struggling readers
        time_on_word = time.time() - self._word_start_time
        if attempts >= 2 and self._realtime_manager and time_on_word > 6.0:
            started = await self._start_realtime(expected, azure_insights)
            if started:
                return  # Switched to realtime brain

        # Regular brain handles this
        if self._tutor_task and not self._tutor_task.done():
            self._tutor_task.cancel()
        self._tutor_task = asyncio.create_task(self._run_tutor_decision(tutor_params, azure_insights))

    # ------------------------------------------------------------------
    # Tutor invocation (regular brain)
    # ------------------------------------------------------------------

    async def _run_tutor_decision(self, params: Dict[str, Any], azure_insights: Optional[WordAssessment] = None) -> None:
        """Full LLM tutor invocation (regular brain)."""
        if self._brain_mode != TutorBrainMode.REGULAR:
            logger.info(f"Regular tutor decision skipped - brain mode is {self._brain_mode.value}")
            return

        try:
            word_index = int(params.get("word_index", -1))
            expected_word = str(params.get("word", ""))
            if word_index != self._session_state.current_index:
                return

            if azure_insights:
                self._phoneme_history.record_azure(expected_word, azure_insights)

            tools_used = self._tutor_memory.tools_used_for(word_index)
            memory_summary = self._tutor_memory.prompt_summary(word_index=word_index, expected_word=expected_word)
            phoneme_summary = self._phoneme_history.get_session_summary()

            response = await self._tutor_agent.decide(
                **params,
                memory_summary=memory_summary,
                azure_insights=azure_insights,
                phoneme_history_summary=phoneme_summary,
                tools_used_this_word=tools_used,
                child_age=self._child_age,
            )

            if self._brain_mode != TutorBrainMode.REGULAR:
                logger.info(f"Regular tutor response discarded - brain mode changed to {self._brain_mode.value}")
                return

            if response and (word_index == self._session_state.current_index):
                self._tutor_memory.record(
                    word_index=word_index,
                    expected_word=expected_word,
                    tool_name=response.type,
                    reason=f"LLM_Decision: tool={response.type}",
                )
                try:
                    self._tutor_memory.set_active_from_response(
                        word_index=word_index,
                        expected_word=expected_word,
                        tool_name=response.type,
                        payload=response.payload or {},
                    )
                except Exception:
                    self._tutor_memory.clear_active()

                self._tutor_memory.open_response_window(
                    tool_name=response.type,
                    word_index=word_index,
                    expected_word=expected_word,
                    payload=response.payload or {},
                )

                logger.info(f"Sending tutor response: tool={response.type}")
                await _send_tutor_action(self._ws, response, self._active_episode)
        except asyncio.CancelledError:
            logger.info("Tutor task cancelled (User likely corrected themselves)")
        except Exception as e:
            logger.error(f"Error in tutor task: {e}", exc_info=True)

    async def _run_tutor_forced(
        self,
        params: Dict[str, Any],
        *,
        forced_tool: str,
        decision_reason: str,
        extra_memory: str = "",
    ) -> None:
        """Forced-tool tutor step for coaching episodes."""
        if self._brain_mode != TutorBrainMode.REGULAR:
            logger.info(f"Regular tutor forced skipped - brain mode is {self._brain_mode.value}")
            return

        try:
            word_index = int(params.get("word_index", -1))
            expected_word = str(params.get("word", ""))
            if word_index != self._session_state.current_index:
                return

            tools_used = self._tutor_memory.tools_used_for(word_index)
            phoneme_summary = self._phoneme_history.get_session_summary()
            base_summary = self._tutor_memory.prompt_summary(word_index=word_index, expected_word=expected_word)
            memory_summary = base_summary + (f"\n{extra_memory}" if extra_memory else "")

            response = await self._tutor_agent.decide(
                **params,
                forced_tool=forced_tool,
                memory_summary=memory_summary,
                decision_reason=decision_reason,
                phoneme_history_summary=phoneme_summary,
                tools_used_this_word=tools_used,
                child_age=self._child_age,
            )

            if self._brain_mode != TutorBrainMode.REGULAR:
                logger.info(f"Regular tutor forced response discarded - brain mode changed to {self._brain_mode.value}")
                return

            if response and (word_index == self._session_state.current_index):
                self._tutor_memory.record(
                    word_index=word_index,
                    expected_word=expected_word,
                    tool_name=response.type,
                    reason=decision_reason,
                )
                try:
                    self._tutor_memory.set_active_from_response(
                        word_index=word_index,
                        expected_word=expected_word,
                        tool_name=response.type,
                        payload=response.payload or {},
                    )
                except Exception:
                    self._tutor_memory.clear_active()

                self._tutor_memory.open_response_window(
                    tool_name=response.type,
                    word_index=word_index,
                    expected_word=expected_word,
                    payload=response.payload or {},
                )

                logger.info(f"Sending forced tutor response: tool={response.type}")
                await _send_tutor_action(self._ws, response, self._active_episode)
        except asyncio.CancelledError:
            logger.info("Tutor forced task cancelled")
        except Exception as e:
            logger.error("Error in forced tutor task: %s", e, exc_info=True)

    # ------------------------------------------------------------------
    # Azure pronunciation assessment
    # ------------------------------------------------------------------

    async def _get_azure_insights(self, expected_word: str) -> Optional[WordAssessment]:
        """Get Azure pronunciation assessment with timeout. Never raises."""
        if not self._azure_service:
            return None
        try:
            audio_bytes = self._scorer.get_word_audio_bytes(max_seconds=5.0)
            if not audio_bytes or len(audio_bytes) < 3200:
                logger.warning("Insufficient audio for Azure assessment")
                return None
            settings = get_settings()
            result = await asyncio.wait_for(
                self._azure_service.assess(audio_bytes, expected_word),
                timeout=settings.azure_timeout_seconds,
            )
            return result
        except asyncio.TimeoutError:
            logger.warning(f"Azure assessment timed out for word '{expected_word}'")
            return None
        except Exception as e:
            logger.warning(f"Azure assessment failed for word '{expected_word}': {e}")
            return None

    # ------------------------------------------------------------------
    # Realtime brain management
    # ------------------------------------------------------------------

    async def _start_realtime(self, expected_word: str, azure_insights: Optional[WordAssessment]) -> bool:
        """Spin up a Realtime API session for conversational tutoring."""
        if not self._realtime_manager:
            return False

        if self._brain_mode == TutorBrainMode.REALTIME and self._realtime_manager.is_active:
            logger.debug(f"REALTIME: Already active, skipping new session for '{expected_word}'")
            return True

        logger.info("Switching to REALTIME tutor brain")
        self._brain_mode = TutorBrainMode.REALTIME

        if self._tutor_task and not self._tutor_task.done():
            self._tutor_task.cancel()
            logger.info("Cancelled regular brain task")

        # Build tutoring context
        tools_used = self._tutor_memory.tools_used_for(self._session_state.current_index)
        phoneme_summary = self._phoneme_history.get_session_summary()

        context = TutoringContext(
            word=expected_word,
            word_index=self._session_state.current_index,
            attempts=self._session_state.get_attempts_for_current(),
            azure_insights=azure_insights,
            phoneme_history_summary=phoneme_summary,
            tools_already_tried=tools_used,
            story_title=self._story.title,
            story_context=f"Reading story: {self._story.title}",
        )

        # Sync callback wrappers (realtime provider expects sync callables)
        def audio_cb(audio_bytes: bytes) -> None:
            asyncio.create_task(self._on_realtime_audio(audio_bytes))

        def audio_done_cb() -> None:
            asyncio.create_task(self._on_realtime_audio_done())

        def transcript_cb(text: str, is_final: bool) -> None:
            self._on_realtime_transcript(text, is_final)

        def tool_cb(name: str, args: Dict[str, Any]) -> None:
            asyncio.create_task(self._on_realtime_tool_call(name, args))

        def end_cb(success: bool, reason: str) -> None:
            asyncio.create_task(self._on_realtime_end(success, reason))

        last_attempt_audio = self._scorer.get_word_audio_bytes(max_seconds=3.0)
        if last_attempt_audio:
            logger.info(f"REALTIME: Extracted {len(last_attempt_audio)//2} samples ({len(last_attempt_audio)//32}ms) of last attempt audio")
        else:
            logger.info("REALTIME: No prior audio to send - fresh session")

        started = await self._realtime_manager.start_session(
            context=context,
            on_audio_output=audio_cb,
            on_audio_done=audio_done_cb,
            on_transcript=transcript_cb,
            on_tool_call=tool_cb,
            on_session_end=end_cb,
            initial_audio_bytes=last_attempt_audio,
        )

        if started:
            logger.info(f"REALTIME SESSION STARTED for word '{expected_word}'")
            await self._ws.send_json({
                "type": "realtime_mode_start",
                "word": expected_word,
                "word_index": self._session_state.current_index,
            })
        else:
            logger.warning("Realtime session failed to start - reverting to REGULAR brain")
            self._brain_mode = TutorBrainMode.REGULAR

        return started

    async def _on_realtime_end(self, success: bool, reason: str) -> None:
        """Handle end of Realtime tutoring session."""
        logger.info(f"REALTIME SESSION ENDED: success={success}, reason={reason}")

        logger.info("Switching back to REGULAR tutor brain")
        self._brain_mode = TutorBrainMode.REGULAR
        self._is_tutor_speaking = False

        try:
            await self._ws.send_json({
                "type": "realtime_mode_end",
                "success": success,
                "reason": reason,
            })
        except Exception as e:
            logger.warning(f"REALTIME: Failed to send session_end to client: {e}")
            return

        if reason == "asr_detected_correct":
            logger.info("Realtime session ended by ASR - word already advanced")
            return

        if success and reason == "word_correct":
            expected_word = self._session_state.expected_word()
            if expected_word:
                word_result = self._session_state.register_attempt(expected_word, in_active_episode=False)
                try:
                    await self._send_match_success(word_result, celebrate=False)
                except Exception as e:
                    logger.warning(f"REALTIME: Failed to send match_success: {e}")
                self._tutor_memory.clear_active()
                self._tutor_memory.close_response_window("realtime_success")

                if self._session_state.current_index != self._last_word_index:
                    self._last_word_index = self._session_state.current_index
                    self._scorer.mark_word_start()
                    self._word_start_time = time.time()

    # Thin realtime callbacks

    async def _on_realtime_audio(self, audio_bytes: bytes) -> None:
        """Forward audio from Realtime API to client."""
        self._is_tutor_speaking = True
        audio_b64 = base64.b64encode(audio_bytes).decode("ascii")
        await self._ws.send_json({
            "type": "realtime_audio",
            "audio": audio_b64,
            "format": "pcm16",
        })

    async def _on_realtime_audio_done(self) -> None:
        """Notify frontend that tutor finished speaking."""
        self._is_tutor_speaking = False
        logger.info("REALTIME: Tutor audio done - signaling frontend to resume audio")
        await self._ws.send_json({"type": "realtime_audio_done"})

    async def _on_realtime_tool_call(self, tool_name: str, args: Dict[str, Any]) -> None:
        """Forward tool calls from Realtime API to frontend."""
        await self._ws.send_json({
            "type": "tutor_action",
            "action": tool_name,
            "payload": args,
            "source": "realtime",
        })

    def _on_realtime_transcript(self, text: str, is_final: bool) -> None:
        """Log transcription from Realtime API."""
        logger.info(f"REALTIME: Child said: '{text}' (final={is_final})")

    # ------------------------------------------------------------------
    # Audio chunk processing (the big method)
    # ------------------------------------------------------------------

    async def _handle_audio_chunk(self, message: Dict[str, Any]) -> None:
        """Process an audio chunk: route, transcribe, match, detect errors, invoke tutor."""
        if not self._is_recording:
            return

        # Realtime audio routing
        if self._brain_mode == TutorBrainMode.REALTIME and self._realtime_manager and self._realtime_manager.is_active:
            audio_bytes = base64.b64decode(message["data"])
            logger.debug(f"REALTIME AUDIO: Routing {len(audio_bytes)} bytes to Realtime API")
            await self._realtime_manager.send_audio(audio_bytes)
            if self._settings.realtime_disable_local_asr:
                return

        self._scorer.add_audio(message["data"])
        transcript_text, word_data = await self._scorer.get_transcript_data_async()

        # Send transcription to frontend (skip during realtime to avoid conflicts)
        if transcript_text and self._brain_mode != TutorBrainMode.REALTIME:
            await self._ws.send_json({"type": "transcription_update", "text": transcript_text})

        # Dual-layer filtering
        expected_raw = self._session_state.expected_word() if self._session_state.expected_word() else ""
        expected_clean = _strip_punctuation(expected_raw)
        already_read_words = set(_strip_punctuation(w) for w in self._story.words[:self._session_state.current_index])

        current_word_data = [
            (w, abs_pos) for (w, abs_pos) in word_data
            if abs_pos > self._scorer.committed_sample_position
            and (_strip_punctuation(w) == expected_clean or _strip_punctuation(w) not in already_read_words)
        ]

        if current_word_data:
            logger.debug(
                f"FILTER: committed={self._scorer.committed_sample_position}, "
                f"expected='{expected_clean}', passed={[(w, pos) for w, pos in current_word_data[:3]]}"
            )

        # Response window check (before word matching)
        current_word_data = await self._check_response_window(current_word_data)

        # Word matching loop
        while current_word_data and not self._session_state.complete:
            expected_word = self._session_state.expected_word()
            if not expected_word:
                break

            # Try to match current expected word
            current_attempts = self._session_state.get_attempts_for_current()
            in_episode = self._active_episode is not None and self._active_episode.word_index == self._session_state.current_index
            match_idx, score = self._scorer.find_match(
                current_word_data, expected_word,
                attempts=current_attempts, in_episode=in_episode,
            )

            if match_idx != -1:
                logger.info(f"Matched word '{expected_word}' (Score: {score:.2f})")

                if self._tutor_task and not self._tutor_task.done():
                    self._tutor_task.cancel()
                    logger.info("Cancelled pending tutor task due to correct match")

                # ASR interruption during realtime
                if self._brain_mode == TutorBrainMode.REALTIME and self._realtime_manager and self._realtime_manager.is_active:
                    logger.info(f"ASR detected correct word '{expected_word}' during realtime mode - interrupting tutor")
                    await self._realtime_manager.interrupt_for_asr_success()
                    self._brain_mode = TutorBrainMode.REGULAR

                word_result = self._session_state.register_attempt(expected_word, in_active_episode=False)
                await self._send_match_success(word_result, celebrate=True)
                self._tutor_memory.clear_active()
                self._tutor_memory.close_response_window("word_advanced")

                # Clear episode on word success
                if self._active_episode and self._active_episode.word_index == self._last_word_index:
                    logger.info(f"EPISODE {self._active_episode.episode_id}: ended - word correct")
                    self._active_episode = None

                matched_word_abs_sample = current_word_data[match_idx][1]
                self._scorer.commit_match(matched_word_abs_sample)
                self._scorer.clear_buffer_for_new_word()

                # Mark start of new word
                if self._session_state.current_index != self._last_word_index:
                    self._last_word_index = self._session_state.current_index
                    self._scorer.mark_word_start()
                    self._word_start_time = time.time()
                    logger.info(f"Advanced to word index {self._last_word_index}")

                current_word_data = current_word_data[match_idx + 1:]
                continue

            # No match — error detection
            if len(current_word_data) > 0:
                spoken_word = current_word_data[0][0]
                spoken_abs_sample = current_word_data[0][1]

                # Phase B: segment repeat detection during active coaching
                active = self._tutor_memory.active
                if (
                    active
                    and active.word_index == self._session_state.current_index
                    and active.tool_name == "prompt_phonetic_sound"
                    and not active.sound_confirmed
                    and active.matches_sound_repeat(spoken_word)
                ):
                    logger.info("CoachLoop: confirmed prompted sound for '%s' via '%s'", expected_word, spoken_word)
                    active.mark_progress()
                    self._scorer.commit_match(spoken_abs_sample)

                    self._last_intervention_time = time.time()
                    follow_params = {
                        "word": expected_word,
                        "word_index": self._session_state.current_index,
                        "correct": False,
                        "attempts": self._session_state.get_attempts_for_current(),
                        "transcript": spoken_word,
                        "story_context": f"Reading story: {self._story.title}",
                        "error_type": "InterventionProgress",
                    }
                    if self._tutor_task and not self._tutor_task.done():
                        self._tutor_task.cancel()
                    self._tutor_task = asyncio.create_task(
                        self._run_tutor_forced(
                            follow_params,
                            forced_tool="model_blending_assist",
                            decision_reason="PhaseB_CoachLoop: student repeated prompted sound; continue by blending into the whole word",
                            extra_memory=(
                                "The student successfully repeated the sound/segment you prompted. "
                                "Now help them blend the next parts and read the *whole* word. "
                                "Keep it brief and child-friendly."
                            ),
                        )
                    )
                    break

                if len(spoken_word) > 1:
                    in_episode = self._active_episode is not None and self._active_episode.word_index == self._session_state.current_index
                    word_result = self._session_state.register_attempt(spoken_word, in_active_episode=in_episode)
                    attempts = self._session_state.get_attempts_for_current()

                    if attempts >= 2 and (time.time() - self._last_intervention_time > self.MIN_INTERVENTION_INTERVAL):
                        logger.info(
                            f"TUTOR INVOCATION: word_index={self._session_state.current_index}, "
                            f"expected='{expected_word}', spoken='{spoken_word}', attempts={attempts}"
                        )
                        self._last_intervention_time = time.time()

                        tutor_params = {
                            "word": expected_word,
                            "word_index": self._session_state.current_index,
                            "correct": False,
                            "attempts": attempts,
                            "transcript": spoken_word,
                            "story_context": f"Reading story: {self._story.title}",
                            "error_type": word_result.error_type or "Phonological",
                        }

                        azure_insights = None
                        if not (self._brain_mode == TutorBrainMode.REALTIME and self._settings.realtime_disable_azure):
                            azure_insights = await self._get_azure_insights(expected_word)

                        if azure_insights:
                            self._phoneme_history.record_azure(expected_word, azure_insights)

                        # Episode management
                        if not self._active_episode or self._active_episode.word_index != self._session_state.current_index:
                            self._active_episode = create_phonics_episode(
                                word_index=self._session_state.current_index,
                                expected_word=expected_word,
                                azure_insights=azure_insights,
                            )
                        elif self._active_episode and azure_insights:
                            should_exit, exit_reason = should_exit_episode(
                                self._active_episode, word_correct=False, azure_current=azure_insights,
                            )
                            if should_exit and "azure" in exit_reason.lower():
                                logger.info(f"EPISODE {self._active_episode.episode_id}: exit due to {exit_reason}")
                                self._active_episode.azure_final = azure_insights
                                self._active_episode = None
                                await self._ws.send_json({
                                    "type": "tutor_action",
                                    "action": "celebrate_improvement",
                                    "payload": {
                                        "message": "You're really getting better! Keep going!",
                                        "reason": exit_reason,
                                    },
                                })

                        # Try realtime mode
                        time_on_word = time.time() - self._word_start_time
                        if self._realtime_manager and time_on_word > 6.0:
                            started = await self._start_realtime(expected_word, azure_insights)
                            if started:
                                break

                        # Regular brain
                        if self._tutor_task and not self._tutor_task.done():
                            self._tutor_task.cancel()
                        self._tutor_task = asyncio.create_task(self._run_tutor_decision(tutor_params, azure_insights))

            break

    # ------------------------------------------------------------------
    # Response window check (extracted from _handle_audio_chunk for clarity)
    # ------------------------------------------------------------------

    async def _check_response_window(self, current_word_data: List) -> List:
        """Check if speech matches response window expectations. Returns remaining word data."""
        if not current_word_data or not self._tutor_memory.response_window:
            return current_word_data

        spoken_word = current_word_data[0][0]
        spoken_abs_sample = current_word_data[0][1]
        current_expected = self._session_state.expected_word() or ""

        # Full word match — let normal matching handle it
        if spoken_word.lower() == current_expected.lower():
            self._tutor_memory.close_response_window("word_correct_detected")
            return current_word_data

        in_window, matched, match_type = self._tutor_memory.check_response_window(
            spoken_word, self._session_state.current_index,
        )

        if not in_window:
            return current_word_data

        if not matched:
            logger.debug(
                f"RESPONSE_WINDOW: No match for '{spoken_word}', window still open (not counting as attempt)"
            )
            return current_word_data

        logger.info(
            f"RESPONSE_WINDOW: Child response matched! "
            f"spoken='{spoken_word}', type={match_type}, "
            f"tool={self._tutor_memory.response_window.tool_name if self._tutor_memory.response_window else 'N/A'}"
        )

        # Consume utterance
        self._scorer.commit_match(spoken_abs_sample)

        tool_name = self._tutor_memory.response_window.tool_name if self._tutor_memory.response_window else ""
        expected_word_for_window = self._tutor_memory.response_window.expected_word if self._tutor_memory.response_window else current_expected
        self._tutor_memory.close_response_window("matched")

        self._last_intervention_time = time.time()
        follow_params = {
            "word": expected_word_for_window,
            "word_index": self._session_state.current_index,
            "correct": False,
            "attempts": self._session_state.get_attempts_for_current(),
            "transcript": spoken_word,
            "story_context": f"Reading story: {self._story.title}",
            "error_type": "ResponseMatched",
        }

        if self._tutor_task and not self._tutor_task.done():
            self._tutor_task.cancel()

        if tool_name == "prompt_phonetic_sound":
            self._tutor_task = asyncio.create_task(
                self._run_tutor_forced(
                    follow_params,
                    forced_tool="model_blending_assist",
                    decision_reason="ResponseWindow: child repeated prompted sound; now blend",
                    extra_memory=(
                        f"The child successfully said '{spoken_word}' after your prompt! "
                        "Now help them blend that sound into the whole word. Be encouraging!"
                    ),
                )
            )
        elif tool_name in ("model_blending_assist", "supply_word_model", "play_word_audio_slow"):
            self._tutor_task = asyncio.create_task(
                self._run_tutor_forced(
                    follow_params,
                    forced_tool="cue_visual_attention",
                    decision_reason="ResponseWindow: child repeated word after modeling; give praise",
                    extra_memory=(
                        f"Great! The child said '{spoken_word}' after your modeling. "
                        "Give brief praise and encourage them to try reading the word in the story!"
                    ),
                )
            )
        else:
            self._tutor_task = asyncio.create_task(
                self._run_tutor_decision(follow_params, None)
            )

        # Skip further processing for this utterance
        return current_word_data[1:]

    # ------------------------------------------------------------------
    # Match success
    # ------------------------------------------------------------------

    async def _send_match_success(self, word_result: Any, celebrate: bool = True) -> None:
        """Send transcription success message to frontend."""
        response_payload = {
            "type": "transcription",
            "word": word_result.word,
            "expected": word_result.expected,
            "correct": word_result.correct,
            "similarity": word_result.similarity,
            "currentIndex": self._session_state.current_index,
            "complete": self._session_state.complete,
            "celebrate": celebrate,
        }
        await self._ws.send_json(response_payload)

        if self._session_state.complete:
            await self._ws.send_json({
                "type": "tutor",
                "helperType": "celebration",
                "message": "You finished the story! High five!",
            })
