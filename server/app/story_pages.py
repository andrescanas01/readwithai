"""Story page splitting module.

This module provides functionality to split story content into
page-sized chunks suitable for illustration generation.
"""

from __future__ import annotations

import re
from typing import List, Dict, Any


def split_story_into_pages(
    content: str,
    words_per_page: int = 50,
) -> List[Dict[str, Any]]:
    """Split story content into page-sized chunks.

    The algorithm preserves sentence boundaries when possible to ensure
    each page contains complete thoughts.

    Args:
        content: The full story text content.
        words_per_page: Target number of words per page (default 50).

    Returns:
        List of page dictionaries with keys:
        - page_number: 1-indexed page number
        - text: The text content of the page
        - word_count: Number of words on the page
    """
    if not content or not content.strip():
        return []

    # Normalize whitespace
    content = re.sub(r"\s+", " ", content.strip())

    # Split into sentences using common sentence-ending punctuation
    # This regex captures the punctuation to keep it with the sentence
    sentence_pattern = r"(?<=[.!?])\s+"
    sentences = re.split(sentence_pattern, content)

    # Filter out empty sentences and strip whitespace
    sentences = [s.strip() for s in sentences if s.strip()]

    if not sentences:
        return []

    pages = []
    current_page_sentences = []
    current_word_count = 0

    for sentence in sentences:
        sentence_words = len(sentence.split())

        # If adding this sentence exceeds the target and we have content,
        # start a new page (but always include at least one sentence per page)
        if current_word_count + sentence_words > words_per_page and current_page_sentences:
            # Finalize current page
            page_text = " ".join(current_page_sentences)
            pages.append({
                "page_number": len(pages) + 1,
                "text": page_text,
                "word_count": current_word_count,
            })
            # Start new page
            current_page_sentences = [sentence]
            current_word_count = sentence_words
        else:
            # Add to current page
            current_page_sentences.append(sentence)
            current_word_count += sentence_words

    # Don't forget the last page
    if current_page_sentences:
        page_text = " ".join(current_page_sentences)
        pages.append({
            "page_number": len(pages) + 1,
            "text": page_text,
            "word_count": current_word_count,
        })

    return pages


def get_page_summary(page_text: str, max_words: int = 10) -> str:
    """Generate a brief summary/title for a page.

    This can be used for labeling illustrations or navigation.

    Args:
        page_text: The text content of the page.
        max_words: Maximum words in the summary.

    Returns:
        A brief summary of the page content.
    """
    words = page_text.split()
    if len(words) <= max_words:
        return page_text

    # Take first few words and add ellipsis
    summary = " ".join(words[:max_words])
    return f"{summary}..."
