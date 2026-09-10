"""Word bank module for extracting and managing story vocabulary.

This module provides functionality to extract words from story content and
add them to a user's known words knowledge base upon story completion.
"""

from __future__ import annotations

import re
from typing import Iterable, List

from .models import add_known_words

_OUTER_PUNCT = ".,!?;:\"()[]{}…—–"
_OUTER_QUOTES = "\"'"


def normalize_word_list(words: Iterable[str]) -> List[str]:
    """Clean and dedupe a list of raw word strings for storage.

    Used by every code path that writes to ``known_words`` (onboarding textarea,
    dashboard textarea, OCR results). Rules:

    - trim whitespace
    - lowercase
    - strip leading/trailing punctuation but keep internal apostrophes/hyphens
    - drop empty tokens and tokens with no alphabetic character
    - dedupe while preserving first-seen order

    Args:
        words: Iterable of raw word strings.

    Returns:
        List of normalized words in first-seen order.
    """
    seen: set[str] = set()
    out: List[str] = []
    for raw in words:
        if not isinstance(raw, str):
            continue
        word = raw.strip().lower()
        word = word.strip(_OUTER_PUNCT)
        word = word.strip(_OUTER_QUOTES)
        if not word:
            continue
        if not re.search(r"[a-z]", word):
            continue
        if word in seen:
            continue
        seen.add(word)
        out.append(word)
    return out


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
