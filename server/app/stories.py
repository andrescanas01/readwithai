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
    story = STORIES.get(story_id)
    if not story:
        raise KeyError(f"Story '{story_id}' not found")
    return story


__all__ = ["Story", "STORIES", "get_story"]
