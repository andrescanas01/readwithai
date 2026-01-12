"""FastAPI application entrypoint for the reading tutor backend."""

from __future__ import annotations

import asyncio
import logging
import sys
import time
import uuid
from datetime import date
from enum import Enum
from typing import Dict, Any, List, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from .config import get_settings
from .database import init_database
from . import auth as auth_module
from . import models
from .progress import ProgressRepository
from .stories import STORIES, get_story
from .transcription import SessionState
from .tutor import TutorAgent, TutorResponse
from .tutor_controller import (
    TutorSessionMemory,
    TutoringEpisode,
    create_phonics_episode,
    should_exit_episode,
)
from .scoring import StreamingScorer
from .azure_pronunciation import get_azure_service, WordAssessment
from .phoneme_tracker import PhonemeHistory
from .realtime_tutor import RealtimeTutoringManager, TutoringContext
from .illustration_routes import router as illustration_router


# =========================================================================
# TUTOR BRAIN MODE - Controls which tutoring brain is active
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
    DISABLED = "disabled"    # No tutoring (story complete, etc.)


# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    stream=sys.stdout,
)
logger = logging.getLogger(__name__)


# =========================================================================
# PYDANTIC MODELS (must be at module level for FastAPI to recognize them)
# =========================================================================

class RegisterRequest(BaseModel):
    username: str
    password: str


class LoginRequest(BaseModel):
    username: str
    password: str


class AuthResponse(BaseModel):
    user_id: int
    token: str


class UserInfoResponse(BaseModel):
    user_id: int
    username: str
    onboarding_completed: bool


class ProfileUpdateRequest(BaseModel):
    birthday: Optional[str] = None
    gender: Optional[str] = None


class KnownWordsRequest(BaseModel):
    words: List[str]


class KnownWordsResponse(BaseModel):
    words: List[str]


class StoryListResponse(BaseModel):
    stories: List[Dict[str, Any]]


class GenerateStoryRequest(BaseModel):
    max_new_words: int = 5
    target_length: int = 50
    topic: Optional[str] = None


class GeneratedStoryResponse(BaseModel):
    story_id: int
    title: str
    content: str
    new_words: List[str]


class CompleteStoryRequest(BaseModel):
    add_words: List[str] = []


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="ReadWithAI Realtime Reading Tutor", version="0.1.0")

    # Initialize database on startup
    init_database()

    # =========================================================================
    # STARTUP CONFIGURATION LOGGING
    # =========================================================================
    logger.info("=" * 60)
    logger.info("READWITHAI TUTOR CONFIGURATION")
    logger.info("=" * 60)
    logger.info(f"  Environment: {settings.app_environment}")
    logger.info(f"  OpenAI Tutor Model: {settings.openai_tutor_model}")
    logger.info(f"  Gemini Tutor Model: {settings.gemini_tutor_model}")
    logger.info(f"  Gemini API Key: {'SET' if settings.gemini_api_key else 'NOT SET'}")
    logger.info(f"  Transcription Model: {settings.transcription_model}")
    logger.info("-" * 60)
    logger.info("  AZURE PRONUNCIATION:")
    logger.info(f"    Enabled: {settings.azure_pronunciation_enabled}")
    logger.info(f"    Key Set: {'YES' if settings.azure_speech_key else 'NO'}")
    logger.info(f"    Region: {settings.azure_speech_region}")
    logger.info(f"    Timeout: {settings.azure_timeout_seconds}s")
    logger.info("-" * 60)
    logger.info("  REALTIME API TUTORING (Experimental):")
    logger.info(f"    *** ENABLED: {settings.enable_realtime_tutoring} ***")
    logger.info(f"    Max Duration: {settings.realtime_max_duration_seconds}s")
    logger.info(f"    Max Turns: {settings.realtime_max_turns}")
    logger.info("=" * 60)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Include illustration/animation routes (Feature 1, 2, 3)
    app.include_router(illustration_router)

    progress_repo = ProgressRepository(settings)
    tutor_agent = TutorAgent(settings)

    @app.get("/health")
    async def health() -> Dict[str, str]:
        return {"status": "ok", "environment": settings.app_environment}

    @app.get("/config")
    async def get_config() -> Dict[str, Any]:
        """Return feature flags and configuration for the frontend."""
        return {
            "realtime_tutoring_enabled": settings.enable_realtime_tutoring,
            "azure_pronunciation_enabled": settings.azure_pronunciation_enabled,
            "environment": settings.app_environment,
        }

    @app.get("/stories")
    async def list_stories() -> Dict[str, Dict[str, str]]:
        return {
            story_id: {"id": story.id, "title": story.title, "level": story.level, "content": story.content}
            for story_id, story in STORIES.items()
        }

    # =========================================================================
    # AUTHENTICATION ENDPOINTS
    # =========================================================================

    def get_current_user(authorization: Optional[str] = Header(None)) -> models.User:
        """Dependency to get current authenticated user."""
        if not authorization:
            raise HTTPException(status_code=401, detail="Authorization header required")

        # Support both "Bearer <token>" and plain "<token>" formats
        token = authorization
        if authorization.startswith("Bearer "):
            token = authorization[7:]

        user = auth_module.get_current_user(token)
        if not user:
            raise HTTPException(status_code=401, detail="Invalid or expired token")
        return user

    @app.post("/auth/register", response_model=AuthResponse)
    async def register(request: RegisterRequest):
        """Register a new user."""
        user, token = auth_module.register_user(request.username, request.password)
        if not user or not token:
            raise HTTPException(status_code=400, detail="Username already exists or invalid credentials")
        return AuthResponse(user_id=user.id, token=token)

    @app.post("/auth/login", response_model=AuthResponse)
    async def login(request: LoginRequest):
        """Login an existing user."""
        user, token = auth_module.login_user(request.username, request.password)
        if not user or not token:
            raise HTTPException(status_code=401, detail="Invalid username or password")
        return AuthResponse(user_id=user.id, token=token)

    @app.get("/auth/me", response_model=UserInfoResponse)
    async def get_me(user: models.User = Depends(get_current_user)):
        """Get current user info."""
        info = auth_module.get_user_info(user)
        return UserInfoResponse(**info)

    @app.post("/auth/logout")
    async def logout(authorization: Optional[str] = Header(None)):
        """Logout current user."""
        if not authorization:
            raise HTTPException(status_code=401, detail="Authorization header required")

        token = authorization
        if authorization.startswith("Bearer "):
            token = authorization[7:]

        auth_module.logout_user(token)
        return {"success": True}

    # =========================================================================
    # USER PROFILE ENDPOINTS
    # =========================================================================

    @app.put("/users/me/profile")
    async def update_profile(
        request: ProfileUpdateRequest,
        user: models.User = Depends(get_current_user),
    ):
        """Update user profile (birthday, gender)."""
        birthday = None
        if request.birthday:
            try:
                birthday = date.fromisoformat(request.birthday)
            except ValueError:
                raise HTTPException(status_code=400, detail="Invalid date format. Use YYYY-MM-DD")

        models.update_user_profile(user.id, birthday=birthday, gender=request.gender)
        return {"success": True}

    @app.post("/users/me/known-words")
    async def add_known_words(
        request: KnownWordsRequest,
        user: models.User = Depends(get_current_user),
    ):
        """Add known words to user's word bank."""
        count = models.add_known_words(user.id, request.words, source="onboarding")
        return {"success": True, "count": count}

    @app.get("/users/me/known-words", response_model=KnownWordsResponse)
    async def get_known_words(user: models.User = Depends(get_current_user)):
        """Get user's known words."""
        words = models.get_known_words(user.id)
        return KnownWordsResponse(words=words)

    @app.post("/users/me/onboarding/complete")
    async def complete_onboarding(user: models.User = Depends(get_current_user)):
        """Mark onboarding as completed."""
        models.update_user_profile(user.id, onboarding_completed=True)
        return {"success": True}

    @app.get("/users/me/stories", response_model=StoryListResponse)
    async def get_user_stories(user: models.User = Depends(get_current_user)):
        """Get all stories for the current user."""
        stories = models.get_user_stories(user.id)
        return StoryListResponse(
            stories=[
                {
                    "id": s.id,
                    "title": s.title,
                    "completed": s.completed,
                    "created_at": s.created_at.isoformat(),
                }
                for s in stories
            ]
        )

    # =========================================================================
    # STORY GENERATION ENDPOINTS
    # =========================================================================

    @app.post("/users/me/stories/generate", response_model=GeneratedStoryResponse)
    async def generate_user_story(
        request: GenerateStoryRequest,
        user: models.User = Depends(get_current_user),
    ):
        """Generate a personalized story using the user's known words."""
        from .story_generator import generate_story

        # Get user's known words
        known_words = models.get_known_words(user.id)

        if not known_words:
            raise HTTPException(
                status_code=400,
                detail="Please add some known words before generating a story"
            )

        # Generate story
        try:
            story = await generate_story(
                known_words=known_words,
                max_new_words=request.max_new_words,
                target_length=request.target_length,
                topic=request.topic,
            )
        except Exception as e:
            logger.error(f"Story generation failed: {e}")
            raise HTTPException(
                status_code=500,
                detail="Failed to generate story. Please try again."
            )

        # Save to database
        saved_story = models.create_user_story(
            user_id=user.id,
            title=story.title,
            content=story.content,
            new_words=story.new_words,
        )

        if not saved_story:
            raise HTTPException(status_code=500, detail="Failed to save story")

        return GeneratedStoryResponse(
            story_id=saved_story.id,
            title=saved_story.title,
            content=saved_story.content,
            new_words=saved_story.new_words,
        )

    @app.get("/users/me/stories/{story_id}")
    async def get_story_by_id(
        story_id: int,
        user: models.User = Depends(get_current_user),
    ):
        """Get a specific story by ID."""
        story = models.get_user_story(story_id)
        if not story or story.user_id != user.id:
            raise HTTPException(status_code=404, detail="Story not found")

        return {
            "id": story.id,
            "title": story.title,
            "content": story.content,
            "new_words": story.new_words,
            "completed": story.completed,
            "created_at": story.created_at.isoformat(),
        }

    @app.post("/users/me/stories/{story_id}/complete")
    async def complete_story(
        story_id: int,
        request: CompleteStoryRequest,
        user: models.User = Depends(get_current_user),
    ):
        """Mark a story as completed and optionally add new words to word bank."""
        story = models.get_user_story(story_id)
        if not story or story.user_id != user.id:
            raise HTTPException(status_code=404, detail="Story not found")

        # Mark story as completed
        models.mark_story_completed(story_id)

        # Add selected words to word bank
        words_added = 0
        if request.add_words:
            words_added = models.add_known_words(
                user.id,
                request.add_words,
                source="story_completion"
            )

        return {
            "success": True,
            "words_added": words_added,
        }

    # =========================================================================
    # WEBSOCKET ENDPOINT
    # =========================================================================

    @app.websocket("/ws/session")
    async def reading_session(websocket: WebSocket, story_id: str = "flopsy", user_id: str | None = None):
        await websocket.accept()
        session_id = str(uuid.uuid4())

        try:
            story = get_story(story_id)
            session_state = SessionState(story_id=story.id, words=story.words)
            logger.info("Session %s started for story %s", session_id, story_id)

            # Send session config to frontend so it knows what features are available
            await websocket.send_json({
                "type": "session_config",
                "realtime_tutoring_enabled": settings.enable_realtime_tutoring,
                "azure_pronunciation_enabled": settings.azure_pronunciation_enabled,
            })
        except KeyError as e:
            logger.error("Story not found: %s", story_id)
            await websocket.send_json({"type": "error", "message": f"Story '{story_id}' not found"})
            await websocket.close()
            return

        scorer = StreamingScorer()
        logger.info("StreamingScorer (ASR) initialized for session %s", session_id)

        # Initialize Azure Pronunciation service (lazy, returns None if not configured/enabled)
        azure_service = get_azure_service()
        if azure_service:
            logger.info("Azure Pronunciation Assessment enabled for session %s", session_id)
        else:
            logger.info("Azure Pronunciation Assessment disabled for session %s", session_id)

        # Initialize Realtime Tutoring Manager (experimental, feature-flagged)
        realtime_manager: Optional[RealtimeTutoringManager] = None
        # Tutor brain mode: which tutor brain is currently active (REGULAR or REALTIME)
        tutor_brain_mode = TutorBrainMode.REGULAR
        if settings.enable_realtime_tutoring:
            realtime_manager = RealtimeTutoringManager(settings)
            logger.info("Realtime Tutoring Mode enabled for session %s", session_id)
        else:
            logger.info("Realtime Tutoring Mode disabled for session %s", session_id)

        tutor_memory = TutorSessionMemory()

        # NEW: Track phoneme history across the session for holistic understanding
        phoneme_history = PhonemeHistory()

        # Track last intervention to avoid spamming
        last_intervention_time = 0.0
        MIN_INTERVENTION_INTERVAL = 5.0 # Seconds between interventions

        # Async Task Management for Tutor
        tutor_task: Optional[asyncio.Task] = None

        # Recording state
        is_recording = False
        # Client playback state: when the tutor is speaking, we suppress hesitation triggers.
        is_tutor_speaking = False

        # Phase B: Active tutoring episode
        active_episode: Optional[TutoringEpisode] = None
        # Track word index to detect word advancement
        last_word_index: int = session_state.current_index
        # Mark initial word start position
        scorer.mark_word_start()
        # Grace period: track when current word started to avoid triggering tutor too soon
        word_start_time: float = time.time()

        async def run_tutor_decision(params: Dict[str, Any], azure_insights: Optional[WordAssessment] = None):
            """Run tutor decision with FULL LLM control (no deterministic ladder).

            This is the REGULAR tutor brain. Only runs when tutor_brain_mode == REGULAR.
            """
            # GUARD: Only run if regular brain is active
            if tutor_brain_mode != TutorBrainMode.REGULAR:
                logger.info(f"Regular tutor decision skipped - brain mode is {tutor_brain_mode.value}")
                return

            try:
                # Avoid sending stale feedback if the user already advanced.
                word_index = int(params.get("word_index", -1))
                expected_word = str(params.get("word", ""))
                if word_index != session_state.current_index:
                    return

                # Record Azure insights to phoneme history for holistic tracking
                if azure_insights:
                    phoneme_history.record_azure(expected_word, azure_insights)

                # Get tools already used on this word
                tools_used = tutor_memory.tools_used_for(word_index)

                # Get memory summary
                memory_summary = tutor_memory.prompt_summary(word_index=word_index, expected_word=expected_word)

                # Get phoneme history summary for session-level patterns
                phoneme_summary = phoneme_history.get_session_summary()

                # FULL LLM CONTROL: Let the LLM decide both what to say AND what tool to use
                response = await tutor_agent.decide(
                    **params,
                    memory_summary=memory_summary,
                    azure_insights=azure_insights,
                    phoneme_history_summary=phoneme_summary,
                    tools_used_this_word=tools_used,
                )

                # Check again before sending (mode may have changed during LLM call)
                if tutor_brain_mode != TutorBrainMode.REGULAR:
                    logger.info(f"Regular tutor response discarded - brain mode changed to {tutor_brain_mode.value}")
                    return

                if response and (word_index == session_state.current_index):
                    tutor_memory.record(
                        word_index=word_index,
                        expected_word=expected_word,
                        tool_name=response.type,
                        reason=f"LLM_Decision: tool={response.type}",
                    )
                    # Phase B: start/replace active tutoring episode for this word.
                    try:
                        tutor_memory.set_active_from_response(
                            word_index=word_index,
                            expected_word=expected_word,
                            tool_name=response.type,
                            payload=response.payload or {},
                        )
                    except Exception:
                        # Active state is a best-effort feature; never break the loop.
                        tutor_memory.clear_active()

                    # RESPONSE WINDOW: Open window for tools that expect a child response
                    tutor_memory.open_response_window(
                        tool_name=response.type,
                        word_index=word_index,
                        expected_word=expected_word,
                        payload=response.payload or {},
                    )

                    # Include episode metadata in wire protocol
                    logger.info(f"Sending tutor response: tool={response.type}")
                    await _send_tutor_action(websocket, response, active_episode)
            except asyncio.CancelledError:
                # Task was cancelled, but if we have a response ready, we still want to send it
                # This happens when new ASR data arrives while we're preparing the response
                logger.info("Tutor task cancelled (User likely corrected themselves)")
            except Exception as e:
                logger.error(f"Error in tutor task: {e}", exc_info=True)

        async def run_tutor_forced(params: Dict[str, Any], *, forced_tool: str, decision_reason: str, extra_memory: str = ""):
            """Run a tutor step as part of an active coaching episode (Phase B).

            Note: This still uses forced_tool for specific episode steps where we need
            a particular action (like blending after sound practice).

            This is part of the REGULAR tutor brain. Only runs when tutor_brain_mode == REGULAR.
            """
            # GUARD: Only run if regular brain is active
            if tutor_brain_mode != TutorBrainMode.REGULAR:
                logger.info(f"Regular tutor forced skipped - brain mode is {tutor_brain_mode.value}")
                return

            try:
                word_index = int(params.get("word_index", -1))
                expected_word = str(params.get("word", ""))
                if word_index != session_state.current_index:
                    return

                # Get tools already used and phoneme history
                tools_used = tutor_memory.tools_used_for(word_index)
                phoneme_summary = phoneme_history.get_session_summary()

                base_summary = tutor_memory.prompt_summary(word_index=word_index, expected_word=expected_word)
                memory_summary = base_summary + (f"\n{extra_memory}" if extra_memory else "")

                response = await tutor_agent.decide(
                    **params,
                    forced_tool=forced_tool,
                    memory_summary=memory_summary,
                    decision_reason=decision_reason,
                    phoneme_history_summary=phoneme_summary,
                    tools_used_this_word=tools_used,
                )
                # Check again before sending (mode may have changed during LLM call)
                if tutor_brain_mode != TutorBrainMode.REGULAR:
                    logger.info(f"Regular tutor forced response discarded - brain mode changed to {tutor_brain_mode.value}")
                    return

                if response and (word_index == session_state.current_index):
                    tutor_memory.record(
                        word_index=word_index,
                        expected_word=expected_word,
                        tool_name=response.type,
                        reason=decision_reason,
                    )
                    try:
                        tutor_memory.set_active_from_response(
                            word_index=word_index,
                            expected_word=expected_word,
                            tool_name=response.type,
                            payload=response.payload or {},
                        )
                    except Exception:
                        tutor_memory.clear_active()

                    # RESPONSE WINDOW: Open window for tools that expect a child response
                    tutor_memory.open_response_window(
                        tool_name=response.type,
                        word_index=word_index,
                        expected_word=expected_word,
                        payload=response.payload or {},
                    )

                    # Include episode metadata in wire protocol
                    logger.info(f"Sending forced tutor response: tool={response.type}")
                    await _send_tutor_action(websocket, response, active_episode)
            except asyncio.CancelledError:
                logger.info("Tutor forced task cancelled")
            except Exception as e:
                logger.error("Error in forced tutor task: %s", e, exc_info=True)

        async def get_azure_insights_safe(expected_word: str) -> Optional[WordAssessment]:
            """Get Azure pronunciation assessment with timeout and error handling.

            Uses word-isolated audio (only from current word attempt) to avoid
            contamination from prior words or tutor speech.

            Returns None if Azure is disabled, times out, or encounters an error.
            Never raises - always fails gracefully.
            """
            if not azure_service:
                return None

            try:
                # Get audio ONLY from current word attempt (isolated)
                audio_bytes = scorer.get_word_audio_bytes(max_seconds=5.0)
                if not audio_bytes or len(audio_bytes) < 3200:  # Min ~100ms
                    logger.warning("Insufficient audio for Azure assessment")
                    return None

                # Call Azure with timeout from settings
                settings = get_settings()
                result = await asyncio.wait_for(
                    azure_service.assess(audio_bytes, expected_word),
                    timeout=settings.azure_timeout_seconds,
                )
                return result
            except asyncio.TimeoutError:
                logger.warning(f"Azure assessment timed out for word '{expected_word}'")
                return None
            except Exception as e:
                logger.warning(f"Azure assessment failed for word '{expected_word}': {e}")
                return None

        # =====================================================================
        # REALTIME API CALLBACKS (for when realtime tutoring mode is active)
        # =====================================================================
        async def on_realtime_audio_output(audio_bytes: bytes) -> None:
            """Forward audio from Realtime API to client for playback."""
            nonlocal is_tutor_speaking
            is_tutor_speaking = True
            # Send as base64-encoded PCM16 for Web Audio API playback
            import base64
            audio_b64 = base64.b64encode(audio_bytes).decode("ascii")
            await websocket.send_json({
                "type": "realtime_audio",
                "audio": audio_b64,
                "format": "pcm16",
            })

        def on_realtime_transcript(text: str, is_final: bool) -> None:
            """Handle transcription from Realtime API."""
            logger.info(f"REALTIME: Child said: '{text}' (final={is_final})")

        async def on_realtime_tool_call(tool_name: str, args: Dict[str, Any]) -> None:
            """Forward tool calls from Realtime API to frontend."""
            # Build a TutorResponse-like message for frontend
            await websocket.send_json({
                "type": "tutor_action",
                "action": tool_name,
                "payload": args,
                "source": "realtime",
            })

        async def on_realtime_session_end(success: bool, reason: str) -> None:
            """Handle end of Realtime tutoring session."""
            nonlocal tutor_brain_mode, is_tutor_speaking
            logger.info(f"REALTIME SESSION ENDED: success={success}, reason={reason}")

            # SWITCH BRAIN MODE: Re-enable regular brain
            logger.info("Switching back to REGULAR tutor brain")
            tutor_brain_mode = TutorBrainMode.REGULAR
            is_tutor_speaking = False

            # Notify frontend
            await websocket.send_json({
                "type": "realtime_mode_end",
                "success": success,
                "reason": reason,
            })

            # ASR INTERRUPTION: Word was already advanced by ASR detection
            if reason == "asr_detected_correct":
                logger.info("Realtime session ended by ASR - word already advanced")
                return

            # If child got the word correct (via tutor detection), advance the story
            if success and reason == "word_correct":
                expected_word = session_state.expected_word()
                if expected_word:
                    word_result = session_state.register_attempt(expected_word)
                    # celebrate=False because realtime tutor's voice provides celebration
                    await _send_match_success(websocket, word_result, session_state, celebrate=False)
                    tutor_memory.clear_active()
                    tutor_memory.close_response_window("realtime_success")

                    # Phase B: Mark start of new word
                    nonlocal last_word_index, word_start_time
                    if session_state.current_index != last_word_index:
                        last_word_index = session_state.current_index
                        scorer.mark_word_start()
                        word_start_time = time.time()  # Reset grace period for new word

        async def start_realtime_session(expected_word: str, azure_insights: Optional[WordAssessment]) -> bool:
            """Spin up a Realtime API session for conversational tutoring."""
            nonlocal tutor_brain_mode, tutor_task

            if not realtime_manager:
                return False

            # SWITCH BRAIN MODE: Disable regular brain first
            logger.info("Switching to REALTIME tutor brain")
            tutor_brain_mode = TutorBrainMode.REALTIME

            # Cancel any in-flight regular brain work
            if tutor_task and not tutor_task.done():
                tutor_task.cancel()
                logger.info("Cancelled regular brain task")

            # Build tutoring context
            tools_used = tutor_memory.tools_used_for(session_state.current_index)
            phoneme_summary = phoneme_history.get_session_summary()

            context = TutoringContext(
                word=expected_word,
                word_index=session_state.current_index,
                attempts=session_state.get_attempts_for_current(),
                azure_insights=azure_insights,
                phoneme_history_summary=phoneme_summary,
                tools_already_tried=tools_used,
                story_title=story.title,
                story_context=f"Reading story: {story.title}",
            )

            # Create sync wrappers for async callbacks
            def audio_callback(audio_bytes: bytes) -> None:
                asyncio.create_task(on_realtime_audio_output(audio_bytes))

            async def on_realtime_audio_done() -> None:
                """Notify frontend that tutor finished speaking - resume audio capture."""
                nonlocal is_tutor_speaking
                is_tutor_speaking = False
                logger.info("REALTIME: Tutor audio done - signaling frontend to resume audio")
                await websocket.send_json({
                    "type": "realtime_audio_done",
                })

            def audio_done_callback() -> None:
                asyncio.create_task(on_realtime_audio_done())

            def transcript_callback(text: str, is_final: bool) -> None:
                on_realtime_transcript(text, is_final)

            def tool_callback(name: str, args: Dict[str, Any]) -> None:
                asyncio.create_task(on_realtime_tool_call(name, args))

            def end_callback(success: bool, reason: str) -> None:
                asyncio.create_task(on_realtime_session_end(success, reason))

            # Start the session
            started = await realtime_manager.start_session(
                context=context,
                on_audio_output=audio_callback,
                on_audio_done=audio_done_callback,
                on_transcript=transcript_callback,
                on_tool_call=tool_callback,
                on_session_end=end_callback,
            )

            if started:
                # Brain mode already set to REALTIME above
                logger.info(f"REALTIME SESSION STARTED for word '{expected_word}'")

                # Notify frontend
                await websocket.send_json({
                    "type": "realtime_mode_start",
                    "word": expected_word,
                    "word_index": session_state.current_index,
                })
            else:
                # Session failed to start - switch back to regular brain
                logger.warning("Realtime session failed to start - reverting to REGULAR brain")
                tutor_brain_mode = TutorBrainMode.REGULAR

            return started

        try:
            while True:
                try:
                    # check for messages with a timeout to allow periodic tasks (hesitation check)
                    message = await asyncio.wait_for(websocket.receive_json(), timeout=0.5)
                except asyncio.TimeoutError:
                    # Periodic Check: Hesitation
                    # Only check if recording is active AND regular brain is active
                    if is_recording and (not is_tutor_speaking) and not session_state.complete and tutor_brain_mode == TutorBrainMode.REGULAR:
                        elapsed = time.time() - session_state.last_activity_time
                        time_since_last_intervention = time.time() - last_intervention_time
                        
                        # If stuck for > 4s and haven't intervened recently
                        if elapsed > 4.0 and time_since_last_intervention > MIN_INTERVENTION_INTERVAL:
                            logger.info(f"Hesitation detected (elapsed: {elapsed:.1f}s)")
                            
                            # Update timestamp immediately to prevent re-triggering while task runs
                            last_intervention_time = time.time()

                            # Prepare params
                            expected = session_state.expected_word()
                            attempts = session_state.get_attempts_for_current()

                            logger.info(f"TUTOR INVOCATION (Hesitation): word_index={session_state.current_index}, "
                                       f"expected='{expected}', attempts={attempts}, "
                                       f"word_attempts_state={dict(session_state.word_attempts)}")

                            tutor_params = {
                                "word": expected,
                                "word_index": session_state.current_index,
                                "correct": False,
                                "attempts": attempts,
                                "transcript": "(Silence/Hesitation)",
                                "story_context": f"Reading story: {story.title}",
                                "error_type": "Hesitation" if attempts == 0 else "Struggle"
                            }

                            # Get Azure insights if struggling (attempts >= 2)
                            azure_insights = None
                            if attempts >= 2:
                                azure_insights = await get_azure_insights_safe(expected)

                                # Record to phoneme history for holistic tracking
                                if azure_insights:
                                    phoneme_history.record_azure(expected, azure_insights)

                                # Phase B: Create episode on struggle if none exists
                                if not active_episode or active_episode.word_index != session_state.current_index:
                                    active_episode = create_phonics_episode(
                                        word_index=session_state.current_index,
                                        expected_word=expected,
                                        azure_insights=azure_insights,
                                    )
                                elif active_episode and azure_insights:
                                    # Check if we should exit the episode (improvement detected)
                                    should_exit, exit_reason = should_exit_episode(
                                        active_episode,
                                        word_correct=False,
                                        azure_current=azure_insights,
                                    )
                                    if should_exit and "azure" in exit_reason.lower():
                                        logger.info(f"EPISODE {active_episode.episode_id}: exit due to {exit_reason}")
                                        # Store final Azure result and clear episode
                                        active_episode.azure_final = azure_insights
                                        active_episode = None
                                        # Send celebration for improvement!
                                        await websocket.send_json({
                                            "type": "tutor_action",
                                            "action": "celebrate_improvement",
                                            "payload": {
                                                "message": "Great job! You're getting better at that sound!",
                                                "reason": exit_reason,
                                            }
                                        })

                            # REALTIME MODE: Try conversational tutoring on hesitation if struggling
                            # Grace period: only trigger if reader has been on this word for 3+ seconds
                            time_on_word = time.time() - word_start_time
                            if attempts >= 2 and realtime_manager and time_on_word > 3.0:
                                started = await start_realtime_session(expected, azure_insights)
                                if started:
                                    continue  # Switched to realtime brain
                                # else: realtime failed to start, fall through to regular brain

                            # Regular brain handles this
                            if tutor_task and not tutor_task.done():
                                tutor_task.cancel()
                            tutor_task = asyncio.create_task(run_tutor_decision(tutor_params, azure_insights))

                    continue

                msg_type = message.get("type")

                if msg_type == "start_recording":
                    is_recording = True
                    logger.info("Recording started")
                    # Update activity time to avoid immediate hesitation trigger
                    session_state.last_activity_time = time.time()
                    is_tutor_speaking = False

                elif msg_type == "stop_recording":
                    is_recording = False
                    logger.info("Recording stopped")
                    # Cancel any pending tutor task
                    if tutor_task and not tutor_task.done():
                        tutor_task.cancel()
                    # End any active realtime session
                    if tutor_brain_mode == TutorBrainMode.REALTIME and realtime_manager:
                        await realtime_manager.end_session("recording_stopped")
                        tutor_brain_mode = TutorBrainMode.REGULAR

                elif msg_type == "tutor_playback":
                    # Client tells us when tutor audio is playing so we don't interpret it as hesitation.
                    playing = bool(message.get("playing", False))
                    is_tutor_speaking = playing
                    session_state.last_activity_time = time.time()

                    # RESPONSE WINDOW: Activate window when playback ends
                    if not playing and tutor_memory.response_window:
                        tutor_memory.activate_response_window()
                        logger.info("RESPONSE_WINDOW: Activated (tutor audio ended)")

                elif msg_type == "audio_chunk":
                    # Double check we are recording
                    if not is_recording:
                        continue

                    # DUAL ROUTING: Send audio to Realtime API AND ASR (for interruption detection)
                    if tutor_brain_mode == TutorBrainMode.REALTIME and realtime_manager and realtime_manager.is_active:
                        import base64
                        audio_bytes = base64.b64decode(message["data"])
                        logger.debug(f"REALTIME AUDIO: Routing {len(audio_bytes)} bytes to Realtime API")
                        await realtime_manager.send_audio(audio_bytes)
                        # Don't continue - also send to ASR below for word detection

                    scorer.add_audio(message["data"])
                    
                    transcript_text, word_data = await scorer.get_transcript_data_async()

                    if transcript_text:
                        await websocket.send_json({
                            "type": "transcription_update",
                            "text": transcript_text
                        })

                    # FILTERING: Dual-layer approach
                    # Layer 1: Position-based - only words beyond committed position
                    # Layer 2: Story-aware - exclude earlier story words UNLESS it matches current expected
                    expected = session_state.expected_word().lower() if session_state.expected_word() else ""
                    already_read_words = set(w.lower() for w in story.words[:session_state.current_index])

                    current_word_data = [
                        (w, abs_pos) for (w, abs_pos) in word_data
                        if abs_pos > scorer.committed_sample_position
                        and (w.lower() == expected or w.lower() not in already_read_words)
                    ]

                    if current_word_data:
                        logger.info(f"FILTER DEBUG: committed_pos={scorer.committed_sample_position}, "
                                   f"expected='{expected}', already_read={len(already_read_words)} words, "
                                   f"passed_filter={[(w, pos) for w, pos in current_word_data[:3]]}")

                    # =====================================================================
                    # RESPONSE WINDOW CHECK - evaluate child speech as response to tutor
                    # This happens BEFORE word matching to prevent counting prompted sounds
                    # as failed word attempts (e.g., "kuh" after tutor says "say the k sound")
                    # =====================================================================
                    if current_word_data and tutor_memory.response_window:
                        spoken_word = current_word_data[0][0]
                        spoken_abs_sample = current_word_data[0][1]
                        current_expected = session_state.expected_word() or ""

                        # First check: did they say the full word correctly? Let normal matching handle it.
                        if spoken_word.lower() == current_expected.lower():
                            # Close window, let normal word matching handle success
                            tutor_memory.close_response_window("word_correct_detected")
                        else:
                            # Check against response window expectations
                            in_window, matched, match_type = tutor_memory.check_response_window(
                                spoken_word, session_state.current_index
                            )

                            if in_window:
                                if matched:
                                    logger.info(
                                        f"RESPONSE_WINDOW: Child response matched! "
                                        f"spoken='{spoken_word}', type={match_type}, "
                                        f"tool={tutor_memory.response_window.tool_name if tutor_memory.response_window else 'N/A'}"
                                    )

                                    # Consume this utterance - don't count as word attempt
                                    scorer.commit_match(spoken_abs_sample)

                                    # Get the tool that prompted this response
                                    tool_name = tutor_memory.response_window.tool_name if tutor_memory.response_window else ""
                                    expected_word_for_window = tutor_memory.response_window.expected_word if tutor_memory.response_window else current_expected
                                    tutor_memory.close_response_window("matched")

                                    # Generate acknowledgment + next step based on what was matched
                                    last_intervention_time = time.time()
                                    follow_params = {
                                        "word": expected_word_for_window,
                                        "word_index": session_state.current_index,
                                        "correct": False,
                                        "attempts": session_state.get_attempts_for_current(),
                                        "transcript": spoken_word,
                                        "story_context": f"Reading story: {story.title}",
                                        "error_type": "ResponseMatched",
                                    }

                                    if tutor_task and not tutor_task.done():
                                        tutor_task.cancel()

                                    # Decide next step based on tool that prompted
                                    if tool_name == "prompt_phonetic_sound":
                                        # They repeated the sound - now help them blend
                                        tutor_task = asyncio.create_task(
                                            run_tutor_forced(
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
                                        # They repeated the word/segments - give praise and let them try
                                        tutor_task = asyncio.create_task(
                                            run_tutor_forced(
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
                                        # Generic follow-up
                                        tutor_task = asyncio.create_task(
                                            run_tutor_decision(follow_params, None)
                                        )

                                    # Skip further processing - response handled
                                    current_word_data = current_word_data[1:]
                                    continue

                                else:
                                    # In window but no match - don't count as attempt, they're still trying
                                    logger.debug(
                                        f"RESPONSE_WINDOW: No match for '{spoken_word}', "
                                        f"window still open (not counting as attempt)"
                                    )
                                    # Continue to normal processing but the response window remains open

                    while current_word_data and not session_state.complete:
                        expected_word = session_state.expected_word()
                        if not expected_word:
                            break

                        # 1. Try to match current expected word
                        match_idx, score = scorer.find_match(current_word_data, expected_word)
                        
                        if match_idx != -1:
                            logger.info(f"Matched word '{expected_word}' (Score: {score:.2f})")

                            # SUCCESS: Cancel any pending tutor help because they got it!
                            if tutor_task and not tutor_task.done():
                                tutor_task.cancel()
                                logger.info("Cancelled pending tutor task due to correct match")

                            # ASR INTERRUPTION: If in realtime mode, interrupt the tutor and celebrate
                            if tutor_brain_mode == TutorBrainMode.REALTIME and realtime_manager and realtime_manager.is_active:
                                logger.info(f"ASR detected correct word '{expected_word}' during realtime mode - interrupting tutor")
                                await realtime_manager.interrupt_for_asr_success()
                                # Reset brain mode immediately (callback will also do this, but be safe)
                                tutor_brain_mode = TutorBrainMode.REGULAR

                            word_result = session_state.register_attempt(expected_word) # Success
                            # celebrate=True for ASR detection (even during realtime, tutor was interrupted)
                            await _send_match_success(websocket, word_result, session_state, celebrate=True)
                            tutor_memory.clear_active()

                            # Close response window on word advancement
                            tutor_memory.close_response_window("word_advanced")

                            # Phase B: Clear episode on word success
                            if active_episode and active_episode.word_index == last_word_index:
                                logger.info(f"EPISODE {active_episode.episode_id}: ended - word correct")
                                active_episode = None

                            # Commit match and trim buffer using absolute sample position
                            matched_word_abs_sample = current_word_data[match_idx][1]
                            scorer.commit_match(matched_word_abs_sample)

                            # Phase B: Mark start of new word for Azure audio isolation
                            if session_state.current_index != last_word_index:
                                last_word_index = session_state.current_index
                                scorer.mark_word_start()
                                word_start_time = time.time()  # Reset grace period for new word
                                logger.info(f"Advanced to word index {last_word_index}")

                            current_word_data = current_word_data[match_idx+1:]
                            continue
                        
                        # 2. No Match Logic (Error Detection)
                        if len(current_word_data) > 0:
                            spoken_word = current_word_data[0][0]
                            spoken_abs_sample = current_word_data[0][1]

                            # Phase B: if we are in an active phonics/blending episode, treat
                            # short segment repeats as progress, not as a failed whole-word attempt.
                            active = tutor_memory.active
                            if (
                                active
                                and active.word_index == session_state.current_index
                                and active.tool_name == "prompt_phonetic_sound"
                                and (not active.sound_confirmed)
                                and active.matches_sound_repeat(spoken_word)
                            ):
                                logger.info("CoachLoop: confirmed prompted sound for '%s' via '%s'", expected_word, spoken_word)
                                active.mark_progress()

                                # Consume this short utterance to avoid re-processing.
                                scorer.commit_match(spoken_abs_sample)

                                # Kick off the next step in the same tutoring episode.
                                last_intervention_time = time.time()
                                follow_params = {
                                    "word": expected_word,
                                    "word_index": session_state.current_index,
                                    "correct": False,
                                    "attempts": session_state.get_attempts_for_current(),
                                    "transcript": spoken_word,
                                    "story_context": f"Reading story: {story.title}",
                                    "error_type": "InterventionProgress",
                                }
                                if tutor_task and not tutor_task.done():
                                    tutor_task.cancel()
                                tutor_task = asyncio.create_task(
                                    run_tutor_forced(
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
                                word_result = session_state.register_attempt(spoken_word)
                                attempts = session_state.get_attempts_for_current()

                                logger.info(f"TUTOR INVOCATION (Error): word_index={session_state.current_index}, "
                                           f"expected='{expected_word}', spoken='{spoken_word}', "
                                           f"attempts={attempts}, word_attempts_state={dict(session_state.word_attempts)}")

                                # Immediate intervention if error is repeated
                                if attempts >= 2 and (time.time() - last_intervention_time > MIN_INTERVENTION_INTERVAL):
                                     # Update timestamp immediately
                                     last_intervention_time = time.time()

                                     tutor_params = {
                                        "word": expected_word,
                                        "word_index": session_state.current_index,
                                        "correct": False,
                                        "attempts": attempts,
                                        "transcript": spoken_word,
                                        "story_context": f"Reading story: {story.title}",
                                        "error_type": word_result.error_type or "Phonological"
                                     }

                                     # Get Azure pronunciation insights for targeted phoneme feedback
                                     azure_insights = await get_azure_insights_safe(expected_word)

                                     # Record to phoneme history
                                     if azure_insights:
                                         phoneme_history.record_azure(expected_word, azure_insights)

                                     # Phase B: Create episode on struggle if none exists
                                     if not active_episode or active_episode.word_index != session_state.current_index:
                                         active_episode = create_phonics_episode(
                                             word_index=session_state.current_index,
                                             expected_word=expected_word,
                                             azure_insights=azure_insights,
                                         )
                                     elif active_episode and azure_insights:
                                         # Check if we should exit the episode (improvement detected)
                                         should_exit, exit_reason = should_exit_episode(
                                             active_episode,
                                             word_correct=False,
                                             azure_current=azure_insights,
                                         )
                                         if should_exit and "azure" in exit_reason.lower():
                                             logger.info(f"EPISODE {active_episode.episode_id}: exit due to {exit_reason}")
                                             active_episode.azure_final = azure_insights
                                             active_episode = None
                                             # Celebrate the improvement!
                                             await websocket.send_json({
                                                 "type": "tutor_action",
                                                 "action": "celebrate_improvement",
                                                 "payload": {
                                                     "message": "You're really getting better! Keep going!",
                                                     "reason": exit_reason,
                                                 }
                                             })

                                     # REALTIME MODE: Try to start conversational tutoring if enabled
                                     # This provides a more natural back-and-forth for struggling readers
                                     # Grace period: only trigger if reader has been on this word for 3+ seconds
                                     time_on_word = time.time() - word_start_time
                                     if realtime_manager and time_on_word > 3.0:
                                         started = await start_realtime_session(expected_word, azure_insights)
                                         if started:
                                             # Switched to realtime brain - skip regular tutor
                                             break
                                         # else: realtime failed to start, fall through to regular brain

                                     # Regular brain handles this
                                     if tutor_task and not tutor_task.done():
                                        tutor_task.cancel()
                                     tutor_task = asyncio.create_task(run_tutor_decision(tutor_params, azure_insights))

                        break

                elif msg_type == "audio_commit":
                    pass 
                elif msg_type == "end_session":
                    logger.info(f"Session {session_id}: End session requested")
                    break

        except WebSocketDisconnect:
            logger.info("Session %s disconnected", session_id)
        except Exception as e:
            logger.error(
                f"Error in session {session_id}: {type(e).__name__}: {str(e)}",
                exc_info=True
            )
            try:
                await websocket.send_json({
                    "type": "error",
                    "message": "An error occurred. Please try again."
                })
            except Exception:
                pass
            try:
                await websocket.close()
            except Exception:
                pass
        finally:
            if tutor_task and not tutor_task.done():
                tutor_task.cancel()
            # Cleanup realtime session if active
            if realtime_manager and realtime_manager.is_active:
                try:
                    await realtime_manager.end_session("session_cleanup")
                except Exception:
                    pass

    return app

async def _send_tutor_action(websocket, tutor_response: Any, episode: Optional[TutoringEpisode] = None):
    """Send tutor action to frontend with optional episode metadata."""
    message = {
        "type": "tutor_action",
        "action": tutor_response.type,
        "payload": tutor_response.payload
    }

    # Include episode metadata for frontend state tracking
    if episode:
        message["episode"] = episode.to_protocol_dict()

    await websocket.send_json(message)

async def _send_match_success(websocket, word_result, session_state, celebrate: bool = True):
    response_payload = {
        "type": "transcription",
        "word": word_result.word,
        "expected": word_result.expected,
        "correct": word_result.correct,
        "similarity": word_result.similarity,
        "currentIndex": session_state.current_index,
        "complete": session_state.complete,
        "celebrate": celebrate,  # Frontend plays celebration sound if True
    }
    await websocket.send_json(response_payload)

    if session_state.complete:
        await websocket.send_json({
            "type": "tutor",
            "helperType": "celebration",
            "message": "You finished the story! High five!",
        })

app = create_app()
