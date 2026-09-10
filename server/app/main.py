"""FastAPI application entrypoint for the reading tutor backend."""

from __future__ import annotations

import asyncio
import logging
import sys
import uuid
from datetime import date
from typing import Dict, Any, List, Optional

from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .config import get_settings
from .database import init_database
from . import auth as auth_module
from . import models
from .stories import STORIES, Story, get_story
from .tutor import TutorAgent
from .illustration_routes import router as illustration_router
from .logging_utils import log_sanitized_exception
from .realtime_routes import router as realtime_router
from .reading_session import ReadingSession, auto_generate_story_media
from .reading_progress import (
    ProgressConflict, acquire_attempt, attempt_events, latest_checkpoint, reading_summary, release_attempt,
)
from .learning_words import (
    LearningContext, ParentWordStatus, add_parent_words, familiar_words, update_parent_word, word_library,
)
from .reading_curriculum import (
    SkillId, TopicId, make_story_plan, public_catalog, starter_for_plan, validate_planned_text,
)
from .reading_preferences import (
    ReadingComfort, create_planned_story, get_preferences, get_story_plan, save_preferences,
)
from .reading_practice import (
    CaregiverSupport, ComprehensionObservation, PracticeStage, learning_summary,
    practice_queue, save_parent_observation, start_practice,
)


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


class PracticeRequest(BaseModel):
    words: list[str] = Field(min_length=1, max_length=3)
    stage: PracticeStage
    request_id: uuid.UUID


class ParentObservationRequest(BaseModel):
    caregiver_support: CaregiverSupport | None = None
    comprehension: ComprehensionObservation | None = None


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
    source: Optional[str] = None
    learning_context: LearningContext = "unspecified"
    learning_status: ParentWordStatus = "known"
    learned_on: Optional[date] = None


class ParentWordUpdateRequest(BaseModel):
    learning_context: LearningContext
    learning_status: ParentWordStatus
    learned_on: Optional[date] = None


class KnownWordsResponse(BaseModel):
    words: List[str]


class KnownWordsScanResponse(BaseModel):
    words: List[str]
    raw_count: int
    truncated: bool


# Allowed sources for known-words writes. Anything else falls back to dashboard_manual.
_KNOWN_WORDS_SOURCES = {"onboarding", "dashboard_manual", "dashboard_ocr", "story_completion"}
# Image upload limits for the OCR scan endpoint
_SCAN_MAX_BYTES = 10 * 1024 * 1024
_SCAN_ALLOWED_MIME = {"image/jpeg", "image/png", "image/webp"}
_SCAN_MAX_WORDS = 500


class StoryListResponse(BaseModel):
    stories: List[Dict[str, Any]]


class GenerateStoryRequest(BaseModel):
    max_new_words: int = Field(default=3, ge=1, le=5)
    target_length: int = Field(default=30, ge=15, le=80)
    topic: Optional[TopicId] = None


class ReadingPreferencesRequest(BaseModel):
    comfort: ReadingComfort = "not_sure"
    practice_skill: SkillId = "short_a"
    topic: TopicId = "pets"


class GeneratedStoryResponse(BaseModel):
    story_id: int
    title: str
    content: str
    new_words: List[str]
    learning_plan: Optional[Dict[str, Any]] = None


class CompleteStoryRequest(BaseModel):
    add_words: List[str] = []
    attempt_id: Optional[str] = None


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="ReadWithAI Realtime Reading Tutor", version="0.1.0")

    # Initialize database on startup
    init_database()

    # Ensure media directories exist for illustrations and animations
    from .media_storage import ILLUSTRATIONS_DIR, ANIMATIONS_DIR
    ILLUSTRATIONS_DIR.mkdir(parents=True, exist_ok=True)
    ANIMATIONS_DIR.mkdir(parents=True, exist_ok=True)

    # =========================================================================
    # STARTUP CONFIGURATION LOGGING
    # =========================================================================
    logger.info("=" * 60)
    logger.info("READWITHAI TUTOR CONFIGURATION")
    logger.info("=" * 60)
    logger.info(f"  Environment: {settings.app_environment}")
    logger.info(f"  OpenAI Tutor Model: {settings.openai_tutor_model}")
    logger.info(f"  Gemini Tutor Model: {settings.gemini_tutor_model}")
    logger.info(f"  Regular Rollout Stage: {settings.regular_tutor_rollout_stage}")
    logger.info(f"  Regular Rollout Weight: {settings.regular_tutor_rollout_weight:g}")
    logger.info(f"  Regular Experiment Stage: {settings.regular_tutor_experiment_stage}")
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
    logger.info(f"    Rollout Stage: {settings.realtime_rollout_stage}")
    logger.info(f"    Rollout Weight: {settings.realtime_rollout_weight:g}")
    logger.info(f"    Experiment Stage: {settings.realtime_experiment_stage}")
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

    # Include realtime tutoring routes (client-side WebRTC)
    app.include_router(realtime_router)

    tutor_agent = TutorAgent(settings)
    app.add_event_handler("shutdown", tutor_agent.aclose)

    @app.get("/health")
    async def health() -> Dict[str, str]:
        return {"status": "ok", "environment": settings.app_environment}

    @app.get("/config")
    async def get_config() -> Dict[str, Any]:
        """Return feature flags and configuration for the frontend."""
        return {
            "realtime_tutoring_enabled": settings.enable_realtime_tutoring,
            "realtime_rollout_stage": settings.realtime_rollout_stage,
            "realtime_experiment_stage": settings.realtime_experiment_stage,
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
        source = request.source if request.source in _KNOWN_WORDS_SOURCES else "dashboard_manual"
        count = await asyncio.to_thread(
            add_parent_words, user.id, request.words, source=source,
            learning_context=request.learning_context, learning_status=request.learning_status,
            learned_on=request.learned_on,
        )
        return {"success": True, "count": count}

    @app.get("/users/me/known-words", response_model=KnownWordsResponse)
    async def get_known_words(user: models.User = Depends(get_current_user)):
        """Get user's known words."""
        words = await asyncio.to_thread(models.get_known_words, user.id)
        return KnownWordsResponse(words=words)

    @app.get("/users/me/word-library")
    async def get_word_library(user: models.User = Depends(get_current_user)) -> dict[str, Any]:
        return await asyncio.to_thread(word_library, user.id)

    @app.patch("/users/me/known-words/{word}")
    async def correct_parent_word(
        word: str, request: ParentWordUpdateRequest, user: models.User = Depends(get_current_user),
    ) -> dict[str, bool]:
        updated = await asyncio.to_thread(
            update_parent_word, user.id, word, learning_context=request.learning_context,
            learning_status=request.learning_status, learned_on=request.learned_on,
        )
        if not updated:
            raise HTTPException(status_code=404, detail="Parent word report not found")
        return {"success": True}

    @app.delete("/users/me/known-words/{word}")
    async def remove_known_word(
        word: str,
        user: models.User = Depends(get_current_user),
    ):
        """Remove a single known word from the user's word bank."""
        removed = await asyncio.to_thread(models.remove_known_word, user.id, word)
        if not removed:
            raise HTTPException(status_code=404, detail="Word not found")
        return {"success": True}

    @app.post("/users/me/known-words/scan", response_model=KnownWordsScanResponse)
    async def scan_known_words(
        file: UploadFile = File(...),
        user: models.User = Depends(get_current_user),
    ):
        """Run OCR on an uploaded image and return candidate words.

        This endpoint never writes to the database. The frontend shows the
        returned list to the user, lets them edit it, and only on confirmation
        does it call POST /users/me/known-words with source="dashboard_ocr".
        """
        from .ocr import OCRConfigurationError, OCRError, parse_words_from_image
        from .word_bank import normalize_word_list

        if file.content_type not in _SCAN_ALLOWED_MIME:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported image type. Use one of: {', '.join(sorted(_SCAN_ALLOWED_MIME))}",
            )

        # Read with a size cap so a malicious upload can't blow up memory.
        chunks: List[bytes] = []
        total = 0
        while True:
            chunk = await file.read(64 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > _SCAN_MAX_BYTES:
                raise HTTPException(
                    status_code=400,
                    detail=f"Image must be {_SCAN_MAX_BYTES // (1024 * 1024)} MB or smaller",
                )
            chunks.append(chunk)

        if total == 0:
            raise HTTPException(status_code=400, detail="Empty file")

        image_bytes = b"".join(chunks)
        logger.info("OCR scan: bytes=%d mime=%s", total, file.content_type)

        try:
            raw_words = await parse_words_from_image(image_bytes, file.content_type)
        except OCRConfigurationError:
            raise HTTPException(status_code=503, detail="OCR is not configured on this server")
        except OCRError as exc:
            log_sanitized_exception(
                logger,
                "OCR scan failed",
                exc,
                level=logging.WARNING,
            )
            raise HTTPException(status_code=502, detail="OCR failed") from exc

        raw_count = len(raw_words)
        normalized = normalize_word_list(raw_words)
        truncated = len(normalized) > _SCAN_MAX_WORDS
        if truncated:
            normalized = normalized[:_SCAN_MAX_WORDS]

        logger.info(
            "OCR scan: raw=%d returned=%d truncated=%s",
            raw_count,
            len(normalized),
            truncated,
        )

        return KnownWordsScanResponse(
            words=normalized,
            raw_count=raw_count,
            truncated=truncated,
        )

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

    @app.get("/users/me/reading-preferences")
    async def read_practice_preferences(user: models.User = Depends(get_current_user)) -> dict[str, Any]:
        return {"preferences": await asyncio.to_thread(get_preferences, user.id), "catalog": public_catalog()}

    @app.put("/users/me/reading-preferences")
    async def update_practice_preferences(
        request: ReadingPreferencesRequest, user: models.User = Depends(get_current_user),
    ) -> dict[str, Any]:
        return await asyncio.to_thread(save_preferences, user.id, **request.model_dump())

    @app.post("/users/me/stories/starter", response_model=GeneratedStoryResponse)
    async def create_starter_story(
        request: GenerateStoryRequest, user: models.User = Depends(get_current_user),
    ) -> GeneratedStoryResponse:
        preferences, known = await asyncio.gather(
            asyncio.to_thread(get_preferences, user.id), asyncio.to_thread(familiar_words, user.id),
        )
        plan = make_story_plan(known, preferences["practice_skill"], request.topic or preferences["topic"],
                               target_length=request.target_length, max_new_words=request.max_new_words)
        try:
            starter = starter_for_plan(plan)
        except ValueError:
            raise HTTPException(422, detail="This short practice needs a larger new-word budget; choose the default practice settings.")
        new_words = [word for word in starter.targets if word not in plan.familiar_words]
        story_id = await asyncio.to_thread(
            create_planned_story, user.id, title=starter.title, content=starter.content,
            new_words=new_words, plan=plan, content_source="starter", comprehension=starter,
        )
        return GeneratedStoryResponse(story_id=story_id, title=starter.title, content=starter.content,
                                      new_words=new_words, learning_plan=await asyncio.to_thread(get_story_plan, user.id, story_id))

    @app.post("/users/me/stories/generate", response_model=GeneratedStoryResponse)
    async def generate_user_story(
        request: GenerateStoryRequest,
        user: models.User = Depends(get_current_user),
    ):
        """Generate a personalized story using the user's known words."""
        from .story_generator import generate_story

        preferences, known_words = await asyncio.gather(
            asyncio.to_thread(get_preferences, user.id), asyncio.to_thread(familiar_words, user.id),
        )
        plan = make_story_plan(known_words, preferences["practice_skill"], request.topic or preferences["topic"],
                               target_length=request.target_length, max_new_words=request.max_new_words)
        starter = None
        content_source = "generated"

        # Generate story
        try:
            story = await generate_story(
                known_words=known_words,
                max_new_words=request.max_new_words,
                target_length=request.target_length,
                topic=request.topic,
                max_retries=2,
                plan=plan,
            )
            if validate_planned_text(story.content, plan):
                raise ValueError("Generated content did not satisfy its saved practice plan")
        except Exception as e:
            log_sanitized_exception(logger, "Story generation failed", e)
            try:
                starter = starter_for_plan(plan)
            except ValueError:
                raise HTTPException(422, detail="No story fit this practice plan. Try the default new-word budget.")
            from .story_generator import GeneratedStory
            story = GeneratedStory(starter.title, starter.content,
                                   [word for word in starter.targets if word not in known_words])
            content_source = "fallback"

        # Save to database
        story_id = await asyncio.to_thread(
            create_planned_story, user.id, title=story.title, content=story.content,
            new_words=story.new_words, plan=plan, content_source=content_source, comprehension=starter,
        )
        saved_story = await asyncio.to_thread(models.get_user_story, story_id)
        if saved_story is None:
            raise HTTPException(status_code=500, detail="Failed to save story")

        # Kick off media generation immediately so it's ready by the time the child finishes reading
        if content_source == "generated":
            asyncio.create_task(auto_generate_story_media(str(saved_story.id), saved_story))

        return GeneratedStoryResponse(
            story_id=saved_story.id,
            title=saved_story.title,
            content=saved_story.content,
            new_words=saved_story.new_words,
            learning_plan=await asyncio.to_thread(get_story_plan, user.id, story_id),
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
            "learning_plan": await asyncio.to_thread(get_story_plan, user.id, story_id),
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

        checkpoint = await asyncio.to_thread(latest_checkpoint, user.id, str(story_id))
        if (checkpoint is None or not checkpoint.complete
                or (request.attempt_id is not None and checkpoint.attempt_id != request.attempt_id)):
            raise HTTPException(status_code=409, detail="Finish the reading attempt before marking this story complete")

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

    @app.get("/users/me/reading-progress")
    async def get_reading_progress(user: models.User = Depends(get_current_user)) -> dict[str, Any]:
        return await asyncio.to_thread(reading_summary, user.id)

    @app.get("/users/me/practice")
    async def get_practice_queue(user: models.User = Depends(get_current_user)) -> dict[str, Any]:
        return await asyncio.to_thread(practice_queue, user.id)

    @app.post("/users/me/practice")
    async def create_word_practice(request: PracticeRequest, user: models.User = Depends(get_current_user)) -> dict[str, Any]:
        try:
            return await asyncio.to_thread(start_practice, user.id, request.words, request.stage, str(request.request_id))
        except ValueError as exc:
            raise HTTPException(409, detail=str(exc))

    @app.get("/users/me/reading-attempts/{attempt_id}/learning-summary")
    async def get_learning_summary(attempt_id: str, user: models.User = Depends(get_current_user)) -> dict[str, Any]:
        try:
            return await asyncio.to_thread(learning_summary, user.id, attempt_id)
        except KeyError:
            raise HTTPException(404, detail="Reading attempt not found")

    @app.patch("/users/me/reading-attempts/{attempt_id}/parent-observation")
    async def update_parent_observation(attempt_id: str, request: ParentObservationRequest,
                                        user: models.User = Depends(get_current_user)) -> dict[str, Any]:
        try:
            return await asyncio.to_thread(save_parent_observation, user.id, attempt_id, **request.model_dump())
        except KeyError:
            raise HTTPException(404, detail="Reading attempt not found")
        except ValueError as exc:
            raise HTTPException(409, detail=str(exc))

    def owned_reading_story(story_id: str, user: models.User | None) -> Story:
        if story_id in STORIES:
            return get_story(story_id)
        if not story_id.isdigit() or user is None:
            raise KeyError("Story unavailable")
        story = models.get_user_story(int(story_id))
        if story is None or story.user_id != user.id:
            raise KeyError("Story unavailable")
        return get_story(story_id)

    @app.get("/users/me/reading-progress/{story_id}")
    async def get_story_progress(story_id: str, user: models.User = Depends(get_current_user)) -> dict[str, Any]:
        try:
            await asyncio.to_thread(owned_reading_story, story_id, user)
        except KeyError:
            raise HTTPException(status_code=404, detail="Story not found")
        checkpoint = await asyncio.to_thread(latest_checkpoint, user.id, story_id)
        return {"checkpoint": checkpoint.to_dict() if checkpoint else None}

    @app.get("/users/me/reading-attempts/{attempt_id}")
    async def get_reading_attempt(attempt_id: str, user: models.User = Depends(get_current_user)) -> dict[str, Any]:
        return {"events": await asyncio.to_thread(attempt_events, user.id, attempt_id)}

    # =========================================================================
    # WEBSOCKET ENDPOINT
    # =========================================================================

    def _resolve_child_age(user_id_str: str | None) -> Optional[int]:
        """Look up child's age from user profile birthday."""
        if not user_id_str:
            return None
        try:
            uid = int(user_id_str)
            profile = models.get_user_profile(uid)
            if profile and profile.birthday:
                today = date.today()
                return today.year - profile.birthday.year - (
                    (today.month, today.day) < (profile.birthday.month, profile.birthday.day)
                )
        except (ValueError, TypeError):
            pass
        return None

    @app.websocket("/ws/session")
    async def ws_reading_session(
        websocket: WebSocket, story_id: str = "flopsy", token: str | None = None,
        progress_version: int = 0, resume_attempt_id: str | None = None,
        resume_token: str | None = None, reread: bool = False, take_over: bool = False,
        start_request_id: str | None = None,
    ):
        verified_user = await asyncio.to_thread(auth_module.get_current_user, token) if token else None
        if token and not verified_user:
            await websocket.accept()
            await websocket.close(code=4401, reason="Invalid or expired token")
            return
        await websocket.accept()
        session_id = str(uuid.uuid4())

        try:
            story = await asyncio.to_thread(owned_reading_story, story_id, verified_user)
        except KeyError:
            logger.error("Requested story was not found")
            await websocket.send_json({"type": "error", "message": f"Story '{story_id}' not found"})
            await websocket.close(code=4404)
            return

        lease = None
        if progress_version:
            if progress_version != 1 or verified_user is None:
                await websocket.close(code=4401)
                return
            if reread and not start_request_id:
                await websocket.close(code=4409)
                return
            try:
                lease = await asyncio.to_thread(
                    acquire_attempt, verified_user.id, story, session_id,
                    attempt_id=resume_attempt_id, resume_token=resume_token, reread=reread,
                    take_over=take_over, start_request_id=start_request_id,
                )
            except ProgressConflict as exc:
                await websocket.send_json({"type": "error", "code": exc.code, "message": "This reading attempt needs your attention."})
                await websocket.close(code=4409)
                return
            except Exception as exc:
                log_sanitized_exception(logger, "Reading session initialization failed", exc)
                await websocket.send_json({"type": "error", "code": "save_failed", "message": "We couldn't open your saved reading."})
                await websocket.close(code=4409)
                return
        try:
            session = ReadingSession(
                websocket=websocket,
                story=story,
                session_id=session_id,
                settings=settings,
                tutor_agent=tutor_agent,
                child_age=await asyncio.to_thread(_resolve_child_age, str(verified_user.id) if verified_user else None),
                stable_subject=str(verified_user.id) if verified_user else session_id,
                progress_lease=lease,
            )
            await session.run()
        finally:
            if lease:
                await asyncio.to_thread(release_attempt, lease)

    return app


# Module-level app instance for uvicorn
app = create_app()
