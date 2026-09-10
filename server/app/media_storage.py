"""Media storage module for illustrations and animations.

This module handles saving and retrieving generated media files
(PNG illustrations and MP4 animations) for story pages.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# Base directories for media storage
MEDIA_DIR = Path(__file__).parent.parent / "data"
ILLUSTRATIONS_DIR = MEDIA_DIR / "illustrations"
ANIMATIONS_DIR = MEDIA_DIR / "animations"


def _ensure_directories() -> None:
    """Ensure media directories exist."""
    ILLUSTRATIONS_DIR.mkdir(parents=True, exist_ok=True)
    ANIMATIONS_DIR.mkdir(parents=True, exist_ok=True)


def _get_illustration_filename(story_id: str, page_number: int) -> str:
    """Generate filename for an illustration."""
    # Sanitize story_id to prevent path traversal
    safe_story_id = "".join(c for c in story_id if c.isalnum() or c in "-_")
    return f"{safe_story_id}_page_{page_number}.png"


def _get_animation_filename(story_id: str, page_number: int) -> str:
    """Generate filename for an animation."""
    safe_story_id = "".join(c for c in story_id if c.isalnum() or c in "-_")
    return f"{safe_story_id}_page_{page_number}.mp4"


def save_illustration(
    story_id: str,
    page_number: int,
    image_bytes: bytes,
) -> str:
    """Save an illustration image to disk.

    Args:
        story_id: The story ID.
        page_number: The page number (1-indexed).
        image_bytes: PNG image data.

    Returns:
        The file path where the image was saved.
    """
    _ensure_directories()

    filename = _get_illustration_filename(story_id, page_number)
    filepath = ILLUSTRATIONS_DIR / filename

    filepath.write_bytes(image_bytes)
    logger.info("Saved illustration page=%s bytes=%s", page_number, len(image_bytes))

    return str(filepath)


def get_illustration_path(story_id: str, page_number: int) -> Optional[str]:
    """Get the file path for an illustration if it exists.

    Args:
        story_id: The story ID.
        page_number: The page number (1-indexed).

    Returns:
        File path if exists, None otherwise.
    """
    filename = _get_illustration_filename(story_id, page_number)
    filepath = ILLUSTRATIONS_DIR / filename

    if filepath.exists():
        return str(filepath)
    return None


def get_illustration_url(story_id: str, page_number: int) -> Optional[str]:
    """Get the API URL for an illustration if it exists.

    Args:
        story_id: The story ID.
        page_number: The page number (1-indexed).

    Returns:
        API URL if illustration exists, None otherwise.
    """
    if get_illustration_path(story_id, page_number):
        return f"/api/illustrations/{story_id}/{page_number}"
    return None


def save_animation(
    story_id: str,
    page_number: int,
    video_bytes: bytes,
) -> str:
    """Save an animation video to disk.

    Args:
        story_id: The story ID.
        page_number: The page number (1-indexed).
        video_bytes: MP4 video data.

    Returns:
        The file path where the video was saved.
    """
    _ensure_directories()

    filename = _get_animation_filename(story_id, page_number)
    filepath = ANIMATIONS_DIR / filename

    filepath.write_bytes(video_bytes)
    logger.info("Saved animation page=%s bytes=%s", page_number, len(video_bytes))

    return str(filepath)


def get_animation_path(story_id: str, page_number: int) -> Optional[str]:
    """Get the file path for an animation if it exists.

    Args:
        story_id: The story ID.
        page_number: The page number (1-indexed).

    Returns:
        File path if exists, None otherwise.
    """
    filename = _get_animation_filename(story_id, page_number)
    filepath = ANIMATIONS_DIR / filename

    if filepath.exists():
        return str(filepath)
    return None


def get_animation_url(story_id: str, page_number: int) -> Optional[str]:
    """Get the API URL for an animation if it exists.

    Args:
        story_id: The story ID.
        page_number: The page number (1-indexed).

    Returns:
        API URL if animation exists, None otherwise.
    """
    if get_animation_path(story_id, page_number):
        return f"/api/animations/{story_id}/{page_number}"
    return None


def delete_illustration(story_id: str, page_number: int) -> bool:
    """Delete an illustration file.

    Args:
        story_id: The story ID.
        page_number: The page number (1-indexed).

    Returns:
        True if deleted, False if file didn't exist.
    """
    path = get_illustration_path(story_id, page_number)
    if path:
        Path(path).unlink()
        logger.info("Deleted illustration page=%s", page_number)
        return True
    return False


def delete_animation(story_id: str, page_number: int) -> bool:
    """Delete an animation file.

    Args:
        story_id: The story ID.
        page_number: The page number (1-indexed).

    Returns:
        True if deleted, False if file didn't exist.
    """
    path = get_animation_path(story_id, page_number)
    if path:
        Path(path).unlink()
        logger.info("Deleted animation page=%s", page_number)
        return True
    return False


def delete_story_media(story_id: str) -> dict:
    """Delete all media files for a story.

    Args:
        story_id: The story ID.

    Returns:
        Dictionary with counts of deleted files.
    """
    illustrations_deleted = 0
    animations_deleted = 0

    # Delete all illustrations for this story
    safe_story_id = "".join(c for c in story_id if c.isalnum() or c in "-_")
    for filepath in ILLUSTRATIONS_DIR.glob(f"{safe_story_id}_page_*.png"):
        filepath.unlink()
        illustrations_deleted += 1

    # Delete all animations for this story
    for filepath in ANIMATIONS_DIR.glob(f"{safe_story_id}_page_*.mp4"):
        filepath.unlink()
        animations_deleted += 1

    logger.info(
        "Deleted story media illustrations=%s animations=%s",
        illustrations_deleted,
        animations_deleted,
    )

    return {
        "illustrations_deleted": illustrations_deleted,
        "animations_deleted": animations_deleted,
    }
