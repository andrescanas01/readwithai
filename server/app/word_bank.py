"""Word bank module for extracting and managing story vocabulary.

This module provides functionality to extract words from story content and
add them to a user's known words knowledge base upon story completion.
"""

from __future__ import annotations

import re
from typing import List

from .models import add_known_words


def extract_story_words(story_content: str) -> List[str]:
    """Extract and normalize words from story content.

    Handles:
    - Punctuation removal
    - Contractions (e.g., "don't" -> "don't")
    - Hyphenated words (kept as-is, e.g., "ice-cream")
    - Case normalization

    Args:
        story_content: The full text content of a story.

    Returns:
        A list of unique, normalized words sorted alphabetically.
    """
    if not story_content or not story_content.strip():
        return []

    # Replace newlines with spaces for uniform processing
    text = story_content.replace("\n", " ")

    # Pattern to match words, including:
    # - Regular words (letters)
    # - Contractions (e.g., don't, it's, we'll)
    # - Hyphenated words (e.g., ice-cream, self-esteem)
    # Note: We use a simple approach - split on whitespace then clean
    raw_words = text.split()

    normalized_words = set()
    for raw_word in raw_words:
        # Remove leading/trailing punctuation but preserve internal apostrophes and hyphens
        # Strip common punctuation from start and end
        word = raw_word.strip(".,!?;:\"'()[]{}…—–")

        # Handle possessives and contractions - keep the apostrophe
        # But clean up any remaining outer quotes
        word = word.strip("\"'")

        # Normalize to lowercase
        word = word.lower()

        # Skip empty words or pure punctuation
        if not word or not re.search(r"[a-z]", word):
            continue

        # Skip words that are just numbers
        if word.isdigit():
            continue

        normalized_words.add(word)

    return sorted(normalized_words)


def add_words_to_knowledge_base(
    user_id: int,
    words: List[str],
    source: str = "story_completion",
) -> int:
    """Add words to a user's known words knowledge base.

    This is a thin wrapper around models.add_known_words that provides
    a story-completion-specific interface.

    Args:
        user_id: The user's database ID.
        words: List of words to add.
        source: The source of the words (default: "story_completion").

    Returns:
        The count of new words added (excludes duplicates).
    """
    if not words:
        return 0

    return add_known_words(user_id, words, source)


def process_story_completion(
    user_id: int,
    story_content: str,
    source: str = "story_completion",
) -> dict:
    """Extract words from a completed story and add them to user's knowledge base.

    This is a convenience function that combines extraction and addition.

    Args:
        user_id: The user's database ID.
        story_content: The full text content of the story.
        source: The source label for the words.

    Returns:
        Dictionary with 'words_added' and 'total_story_words' counts.
    """
    words = extract_story_words(story_content)
    words_added = add_words_to_knowledge_base(user_id, words, source)

    return {
        "words_added": words_added,
        "total_story_words": len(words),
    }
