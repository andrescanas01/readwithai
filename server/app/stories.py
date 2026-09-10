"""Static story catalog for the MVP."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class Story:
    id: str
    title: str
    level: str
    content: str

    @property
    def words(self) -> List[str]:
        return [w for w in self.content.replace("\n", " ").split() if w]


STORIES: Dict[str, Story] = {
    "flopsy": Story(
        id="flopsy",
        title="Flopsy's Garden Adventure",
        level="early-reader",
        content=(
            "Once upon a sunny morning, a curious bunny named Flopsy hopped out of her burrow. "
            "She loved exploring the garden, sniffing the sweet clover and greeting ladybugs. "
            "Today, Flopsy wanted to find the tallest sunflower so she could see the whole meadow."
        ),
    ),
    "river": Story(
        id="river",
        title="River of Sparkles",
        level="intermediate",
        content=(
            "Milo skipped stones across the wide, whispering river. Each skipping stone sent ripples "
            "that shimmered like tiny stars. When a stone sank, Milo listened to the bubbling water "
            "and imagined it cheering him on to try again."
        ),
    ),
}


def get_story(story_id: str) -> Story:
    """Get a story by ID, checking hardcoded stories first, then database.

    Args:
        story_id: Either a hardcoded story ID (flopsy, river) or a numeric database ID

    Returns:
        Story object

    Raises:
        KeyError: If story not found
    """
    # First check hardcoded stories
    story = STORIES.get(story_id)
    if story:
        return story

    # Try to parse as numeric ID for database lookup
    try:
        db_story_id = int(story_id)
    except (ValueError, TypeError):
        raise KeyError(f"Story '{story_id}' not found")

    # Import here to avoid circular imports
    from . import models

    user_story = models.get_user_story(db_story_id)
    if not user_story:
        raise KeyError(f"Story '{story_id}' not found")

    # Convert UserStory to Story object
    return Story(
        id=str(user_story.id),
        title=user_story.title,
        level="custom",
        content=user_story.content,
    )


__all__ = ["Story", "STORIES", "get_story"]
