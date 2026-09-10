"""API routes for story illustrations and word bank features.

This module provides endpoints for:
- Story completion with word bank (Feature 1)
- Story page splitting and illustration generation (Feature 2)
- Animation generation (Feature 3)

These are separate from the main WebSocket tutor flow.
"""

from __future__ import annotations

import asyncio
import logging
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Header, HTTPException
from pydantic import BaseModel

from . import models
from .logging_utils import log_sanitized_exception
from .stories import get_story
from .word_bank import extract_story_words, add_words_to_knowledge_base

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["illustrations"])


# =============================================================================
# AUTHENTICATION DEPENDENCY
# =============================================================================

def get_current_user(authorization: Optional[str] = Header(None)) -> models.User:
    """Dependency to get current authenticated user."""
    from . import auth as auth_module

    if not authorization:
        raise HTTPException(status_code=401, detail="Authorization header required")

    token = authorization
    if authorization.startswith("Bearer "):
        token = authorization[7:]

    user = auth_module.get_current_user(token)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return user


# =============================================================================
# REQUEST/RESPONSE MODELS
# =============================================================================

class StoryCompleteWithWordsRequest(BaseModel):
    """Request body for completing a story with word bank."""
    user_id: int


class StoryCompleteWithWordsResponse(BaseModel):
    """Response after completing story with word bank."""
    words_added: int
    total_story_words: int
    story_completed: bool


class StoryPage(BaseModel):
    """A single page of a story."""
    page_number: int
    text: str
    word_count: int
    illustration_url: Optional[str] = None
    animation_url: Optional[str] = None


class StoryPagesResponse(BaseModel):
    """Response with story split into pages."""
    story_id: str
    title: str
    total_pages: int
    pages: List[StoryPage]


class GenerateIllustrationsRequest(BaseModel):
    """Request to generate illustrations for a story."""
    words_per_page: int = 50
    style: str = "children's book cartoon"
    force_regenerate: bool = False


class GenerateIllustrationsResponse(BaseModel):
    """Response after starting illustration generation."""
    story_id: str
    total_pages: int
    status: str  # "started", "in_progress", "completed", "failed"
    message: str


class AnimatePageRequest(BaseModel):
    """Request to animate a specific page."""
    duration_seconds: int = 4
    force_regenerate: bool = False


class AnimatePageResponse(BaseModel):
    """Response after starting animation generation."""
    story_id: str
    page_number: int
    status: str  # "started", "in_progress", "completed", "failed"
    message: str


class MediaStatusResponse(BaseModel):
    """Status of media generation for a page."""
    story_id: str
    page_number: int
    illustration_status: str
    animation_status: str
    illustration_url: Optional[str] = None
    animation_url: Optional[str] = None


# =============================================================================
# FEATURE 1: STORY COMPLETION WITH WORD BANK
# =============================================================================

@router.post(
    "/stories/{story_id}/complete-with-words",
    response_model=StoryCompleteWithWordsResponse,
    summary="Complete a story and add all words to word bank",
)
async def complete_story_with_words(
    story_id: str,
    request: StoryCompleteWithWordsRequest,
) -> StoryCompleteWithWordsResponse:
    """Complete a story and add ALL words from the story to the user's known_words.

    This endpoint:
    1. Retrieves the story content
    2. Extracts and normalizes all words
    3. Adds them to the user's known_words table (skipping duplicates)
    4. Marks the story as completed

    Args:
        story_id: The story ID (either hardcoded like 'flopsy' or numeric database ID)
        request: Contains user_id

    Returns:
        Count of words added and total story words
    """
    # Get the story
    try:
        story = get_story(story_id)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Story '{story_id}' not found")

    # Verify user exists
    user = models.get_user_by_id(request.user_id)
    if not user:
        raise HTTPException(status_code=404, detail=f"User {request.user_id} not found")

    # Extract words from story content
    words = extract_story_words(story.content)
    total_words = len(words)

    # Add words to knowledge base
    words_added = add_words_to_knowledge_base(
        user_id=request.user_id,
        words=words,
        source="story_completion",
    )

    # Mark story as completed if it's a database story
    story_completed = False
    try:
        db_story_id = int(story_id)
        story_completed = models.mark_story_completed(db_story_id)
    except (ValueError, TypeError):
        # Hardcoded story - can't mark as completed in DB
        story_completed = True  # Conceptually completed

    logger.info(
        "Story completion recorded words_added=%s total_words=%s",
        words_added,
        total_words,
    )

    return StoryCompleteWithWordsResponse(
        words_added=words_added,
        total_story_words=total_words,
        story_completed=story_completed,
    )


# =============================================================================
# FEATURE 2: STORY PAGES AND ILLUSTRATIONS
# =============================================================================

@router.get(
    "/stories/{story_id}/pages",
    response_model=StoryPagesResponse,
    summary="Get story split into pages with illustration URLs",
)
async def get_story_pages(
    story_id: str,
    words_per_page: int = 50,
) -> StoryPagesResponse:
    """Split a story into pages and return with illustration URLs if available.

    Args:
        story_id: The story ID
        words_per_page: Target words per page (default 50)

    Returns:
        Story split into pages with illustration URLs
    """
    from .story_pages import split_story_into_pages
    from .media_storage import get_illustration_url, get_animation_url

    # Get the story
    try:
        story = get_story(story_id)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Story '{story_id}' not found")

    # Split into pages
    pages_data = split_story_into_pages(story.content, words_per_page)

    # Build response with media URLs
    pages = []
    for page_data in pages_data:
        page_num = page_data["page_number"]
        pages.append(
            StoryPage(
                page_number=page_num,
                text=page_data["text"],
                word_count=page_data["word_count"],
                illustration_url=get_illustration_url(story_id, page_num),
                animation_url=get_animation_url(story_id, page_num),
            )
        )

    return StoryPagesResponse(
        story_id=story_id,
        title=story.title,
        total_pages=len(pages),
        pages=pages,
    )


@router.post(
    "/stories/{story_id}/generate-illustrations",
    response_model=GenerateIllustrationsResponse,
    summary="Generate illustrations for all story pages (async)",
)
async def generate_story_illustrations(
    story_id: str,
    request: GenerateIllustrationsRequest,
    background_tasks: BackgroundTasks,
) -> GenerateIllustrationsResponse:
    """Start async generation of illustrations for all story pages.

    This runs in the background and may take several minutes.
    Use GET /stories/{story_id}/pages to check progress.

    Args:
        story_id: The story ID
        request: Configuration for illustration generation

    Returns:
        Status of the generation job
    """
    from .story_pages import split_story_into_pages
    from .illustration_generator import IllustrationGenerator
    from .media_storage import save_illustration

    # Get the story
    try:
        story = get_story(story_id)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Story '{story_id}' not found")

    # Split into pages
    pages = split_story_into_pages(story.content, request.words_per_page)
    total_pages = len(pages)

    async def generate_all_illustrations():
        """Background task to generate all illustrations and chain video generation."""
        from .animation_generator import AnimationGenerator
        from .media_storage import (
            save_animation,
            get_illustration_path,
            get_animation_path,
        )

        illustration_gen = IllustrationGenerator()
        animation_gen = AnimationGenerator()
        force = request.force_regenerate

        async def chain_animation(page_num: int, img_bytes: bytes, text: str):
            """Generate animation for a page (nested background task)."""
            # Check if animation already exists (unless force regenerate)
            if not force and get_animation_path(story_id, page_num):
                logger.info("Animation already exists page=%s; skipping", page_num)
                return

            try:
                video_bytes = await animation_gen.animate_illustration(
                    image_source=img_bytes,  # Use bytes directly (F002 enhancement)
                    page_text=text,
                    duration_seconds=4,  # Veo 3.1 supports 4, 6, or 8 seconds
                )
                if video_bytes:
                    save_animation(story_id, page_num, video_bytes)
                    logger.info("Generated animation page=%s", page_num)
            except Exception as e:
                log_sanitized_exception(
                    logger,
                    f"Failed to generate animation page={page_num}",
                    e,
                )

        for page_data in pages:
            page_num = page_data["page_number"]
            page_text = page_data["text"]

            # Check if illustration already exists (unless force regenerate)
            existing_path = get_illustration_path(story_id, page_num)
            if not force and existing_path:
                logger.info("Illustration already exists page=%s; skipping", page_num)
                # Still chain animation generation if illustration exists but animation doesn't
                # Read existing illustration bytes to pass to animation
                with open(existing_path, "rb") as f:
                    existing_bytes = f.read()
                asyncio.create_task(chain_animation(page_num, existing_bytes, page_text))
                continue

            try:
                # Generate illustration
                image_bytes = await illustration_gen.generate_illustration(
                    page_text=page_text,
                    story_title=story.title,
                    style=request.style,
                )
                if image_bytes:
                    save_illustration(story_id, page_num, image_bytes)
                    logger.info("Generated illustration page=%s", page_num)

                    # Chain: Start video generation with the illustration as first frame
                    # This runs as a nested background task so we don't block other illustrations
                    asyncio.create_task(chain_animation(page_num, image_bytes, page_text))
            except Exception as e:
                log_sanitized_exception(
                    logger,
                    f"Failed to generate illustration page={page_num}",
                    e,
                )

    # Start background task
    background_tasks.add_task(generate_all_illustrations)

    return GenerateIllustrationsResponse(
        story_id=story_id,
        total_pages=total_pages,
        status="started",
        message=f"Generating {total_pages} illustrations in background",
    )


@router.get(
    "/illustrations/{story_id}/{page_number}",
    summary="Serve an illustration image",
)
async def get_illustration(story_id: str, page_number: int):
    """Serve the illustration image for a specific page.

    Args:
        story_id: The story ID
        page_number: The page number (1-indexed)

    Returns:
        PNG image file
    """
    from fastapi.responses import FileResponse
    from .media_storage import get_illustration_path

    path = get_illustration_path(story_id, page_number)
    if not path:
        raise HTTPException(
            status_code=404,
            detail=f"Illustration not found for story {story_id} page {page_number}",
        )

    return FileResponse(path, media_type="image/png")


# =============================================================================
# FEATURE 3: ANIMATIONS
# =============================================================================

@router.post(
    "/stories/{story_id}/pages/{page_number}/animate",
    response_model=AnimatePageResponse,
    summary="Generate animation for a specific page",
)
async def animate_page(
    story_id: str,
    page_number: int,
    request: AnimatePageRequest,
    background_tasks: BackgroundTasks,
) -> AnimatePageResponse:
    """Start async generation of animation for a page illustration.

    Requires the illustration to exist first.
    This runs in the background and may take 30-60 seconds.

    Args:
        story_id: The story ID
        page_number: The page number (1-indexed)
        request: Configuration for animation

    Returns:
        Status of the animation job
    """
    from .story_pages import split_story_into_pages
    from .animation_generator import AnimationGenerator
    from .media_storage import get_illustration_path, get_animation_path, save_animation

    # Get the story
    try:
        story = get_story(story_id)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Story '{story_id}' not found")

    # Check if animation already exists (unless force regenerate)
    if not request.force_regenerate and get_animation_path(story_id, page_number):
        return AnimatePageResponse(
            story_id=story_id,
            page_number=page_number,
            status="completed",
            message="Animation already exists (use force_regenerate=true to regenerate)",
        )

    # Verify illustration exists
    illustration_path = get_illustration_path(story_id, page_number)
    if not illustration_path:
        raise HTTPException(
            status_code=400,
            detail=f"Illustration must be generated first for page {page_number}",
        )

    # Get page text for motion prompt
    pages = split_story_into_pages(story.content)
    if page_number < 1 or page_number > len(pages):
        raise HTTPException(status_code=404, detail=f"Page {page_number} not found")

    page_text = pages[page_number - 1]["text"]

    async def generate_animation():
        """Background task to generate animation."""
        try:
            generator = AnimationGenerator()
            video_bytes = await generator.animate_illustration(
                image_source=illustration_path,
                page_text=page_text,
                duration_seconds=request.duration_seconds,
            )
            if video_bytes:
                save_animation(story_id, page_number, video_bytes)
                logger.info("Generated animation page=%s", page_number)
        except Exception as e:
            log_sanitized_exception(
                logger,
                f"Failed to generate animation page={page_number}",
                e,
            )

    # Start background task
    background_tasks.add_task(generate_animation)

    return AnimatePageResponse(
        story_id=story_id,
        page_number=page_number,
        status="started",
        message="Generating animation in background (may take 30-60 seconds)",
    )


@router.get(
    "/animations/{story_id}/{page_number}",
    summary="Serve an animation video",
)
async def get_animation(story_id: str, page_number: int):
    """Serve the animation video for a specific page.

    Args:
        story_id: The story ID
        page_number: The page number (1-indexed)

    Returns:
        MP4 video file
    """
    from fastapi.responses import FileResponse
    from .media_storage import get_animation_path

    path = get_animation_path(story_id, page_number)
    if not path:
        raise HTTPException(
            status_code=404,
            detail=f"Animation not found for story {story_id} page {page_number}",
        )

    return FileResponse(path, media_type="video/mp4")


@router.get(
    "/stories/{story_id}/pages/{page_number}/media-status",
    response_model=MediaStatusResponse,
    summary="Check generation status for a page",
)
async def get_media_status(story_id: str, page_number: int) -> MediaStatusResponse:
    """Check the status of illustration and animation generation for a page.

    Args:
        story_id: The story ID
        page_number: The page number (1-indexed)

    Returns:
        Status of illustration and animation for the page
    """
    from .media_storage import (
        get_illustration_path,
        get_animation_path,
        get_illustration_url,
        get_animation_url,
    )

    illustration_path = get_illustration_path(story_id, page_number)
    animation_path = get_animation_path(story_id, page_number)

    return MediaStatusResponse(
        story_id=story_id,
        page_number=page_number,
        illustration_status="completed" if illustration_path else "not_started",
        animation_status="completed" if animation_path else "not_started",
        illustration_url=get_illustration_url(story_id, page_number),
        animation_url=get_animation_url(story_id, page_number),
    )
