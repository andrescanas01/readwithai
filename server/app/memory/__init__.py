"""Personalized memory system for the AI reading tutor.

This module provides a Graphiti-based knowledge graph for tracking:
- Phoneme struggles and mastery
- Reading rule understanding
- Word family patterns
- Behavioral learning patterns
- Temporal learning trends

Usage:
    from app.memory import get_memory

    # Initialize at app startup
    memory = await get_memory()

    # Log reading attempts
    await memory.log_reading_attempt(
        child_id="child_123",
        target_word="the",
        transcription="da",
        is_correct=False,
        phonemes_involved=["th"],
    )

    # Get context for tutor
    context = await memory.get_tutor_context("child_123", current_word="through")
"""

from .graphiti_client import (
    ReadingTutorMemory,
    close_memory,
    get_memory,
)
from .schema import (
    EDGE_TYPE_MAP,
    EDGE_TYPES,
    ENTITY_TYPES,
    Child,
    Confusion,
    LearnedFrom,
    Mastery,
    MasteryLevel,
    Morpheme,
    ParticipatedIn,
    Phoneme,
    PhonemeCategory,
    ReadingRule,
    ReadingSession,
    RelatedTo,
    Struggle,
    TrendDirection,
    WordFamily,
)

__all__ = [
    # Client
    "ReadingTutorMemory",
    "get_memory",
    "close_memory",
    # Enums
    "PhonemeCategory",
    "TrendDirection",
    "MasteryLevel",
    # Entity types
    "Phoneme",
    "ReadingRule",
    "WordFamily",
    "Morpheme",
    "Child",
    "ReadingSession",
    # Edge types
    "Struggle",
    "Mastery",
    "Confusion",
    "LearnedFrom",
    "ParticipatedIn",
    "RelatedTo",
    # Type dictionaries
    "ENTITY_TYPES",
    "EDGE_TYPES",
    "EDGE_TYPE_MAP",
]
