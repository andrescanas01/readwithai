"""FastAPI application entrypoint for the reading tutor backend."""

from __future__ import annotations

import asyncio
import logging
import sys
import uuid
from datetime import date
from typing import Dict, Any, List, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from .config import get_settings
from .database import init_database
from . import auth as auth_module
from . import models
from .progress import ProgressRepository
from .stories import STORIES, get_story
from .tutor import TutorAgent
from .illustration_routes import router as illustration_router
from .realtime_routes import router as realtime_router
from .reading_session import ReadingSession, auto_generate_story_media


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

    # Include realtime tutoring routes (client-side WebRTC)
    app.include_router(realtime_router)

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

        # Kick off media generation immediately so it's ready by the time the child finishes reading
        asyncio.create_task(auto_generate_story_media(str(saved_story.id), saved_story))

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
    async def ws_reading_session(websocket: WebSocket, story_id: str = "flopsy", user_id: str | None = None):
        await websocket.accept()
        session_id = str(uuid.uuid4())

        try:
            story = get_story(story_id)
        except KeyError:
            logger.error("Story not found: %s", story_id)
            await websocket.send_json({"type": "error", "message": f"Story '{story_id}' not found"})
            await websocket.close()
            return

        session = ReadingSession(
            websocket=websocket,
            story=story,
            session_id=session_id,
            settings=settings,
            tutor_agent=tutor_agent,
            child_age=_resolve_child_age(user_id),
        )
        await session.run()

    return app


# Module-level app instance for uvicorn
app = create_app()

