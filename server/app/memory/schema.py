"""Graphiti schema for personalized reading tutor memory.

Defines custom entity and edge types for tracking:
- Phoneme struggles (digraphs, blends, vowel sounds)
- Reading rule mastery (silent-e, vowel teams, r-controlled)
- Word family patterns
- Morpheme understanding (prefixes, suffixes)
- Behavioral patterns (hesitation, confidence, improvement trends)
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field


# =============================================================================
# Enums for categorization
# =============================================================================


class PhonemeCategory(str, Enum):
    """Categories of phonemes in English."""

    CONSONANT = "consonant"
    VOWEL = "vowel"
    DIGRAPH = "digraph"  # Two letters, one sound: th, sh, ch
    BLEND = "blend"  # Consonant clusters: bl, st, tr
    VOWEL_TEAM = "vowel_team"  # Vowel pairs: ai, ea, oa
    R_CONTROLLED = "r_controlled"  # ar, er, ir, or, ur
    DIPHTHONG = "diphthong"  # Gliding vowels: oi, oy, ou, ow


class TrendDirection(str, Enum):
    """Direction of learning trend over time."""

    IMPROVING = "improving"
    STABLE = "stable"
    DECLINING = "declining"
    NEW = "new"  # Not enough data yet


class MasteryLevel(str, Enum):
    """Level of mastery for a concept."""

    NOT_PRACTICED = "not_practiced"
    NEEDS_PRACTICE = "needs_practice"
    LEARNING = "learning"
    MASTERED = "mastered"


# =============================================================================
# Custom Entity Types (Nodes in the knowledge graph)
# =============================================================================


class Phoneme(BaseModel):
    """A speech sound unit that children learn to decode.

    Examples: /θ/ (th), /ʃ/ (sh), /bl/ (blend)
    """

    ipa_symbol: Optional[str] = Field(
        None, description="IPA representation of the sound, e.g., /θ/, /ʃ/"
    )
    graphemes: List[str] = Field(
        default_factory=list,
        description="Written representations: ['th'], ['sh'], ['bl']",
    )
    category: Optional[PhonemeCategory] = Field(
        None, description="Type of phoneme"
    )
    difficulty_tier: Optional[int] = Field(
        None, ge=1, le=5, description="Difficulty level 1-5 (1=easy, 5=challenging)"
    )
    example_words: List[str] = Field(
        default_factory=list, description="Common words containing this phoneme"
    )


class ReadingRule(BaseModel):
    """A phonics or decoding rule children learn.

    Examples: silent-e, vowel teams, r-controlled vowels
    """

    name: Optional[str] = Field(
        None, description="Rule identifier: 'silent_e', 'vowel_team_ai'"
    )
    kid_friendly_explanation: Optional[str] = Field(
        None,
        description="Child-friendly explanation: 'Magic E makes the vowel say its name!'",
    )
    example_words: List[str] = Field(
        default_factory=list, description="Words that demonstrate this rule"
    )
    prerequisite_rules: List[str] = Field(
        default_factory=list, description="Rules that should be learned first"
    )


class WordFamily(BaseModel):
    """A rime pattern family that children can use for analogy.

    Examples: -at, -ight, -tion
    """

    pattern: Optional[str] = Field(
        None, description="The word ending pattern: '-at', '-ight', '-tion'"
    )
    common_words: List[str] = Field(
        default_factory=list, description="Words in this family"
    )
    related_rules: List[str] = Field(
        default_factory=list, description="Phonics rules related to this pattern"
    )


class Morpheme(BaseModel):
    """A meaning unit (prefix, suffix, or root).

    Examples: un-, re-, -ing, -tion
    """

    morpheme: Optional[str] = Field(
        None, description="The morpheme: 'un-', '-ing', 'happy'"
    )
    morpheme_type: Optional[str] = Field(
        None, description="Type: 'prefix', 'suffix', 'root'"
    )
    meaning: Optional[str] = Field(
        None, description="What it means: 'not', 'action in progress'"
    )
    kid_friendly_meaning: Optional[str] = Field(
        None, description="Child-friendly explanation"
    )


class Child(BaseModel):
    """A child user of the reading tutor.

    This is the central entity that connects to struggles, mastery, etc.
    """

    display_name: Optional[str] = Field(None, description="Child's display name")
    grade_level: Optional[int] = Field(
        None, ge=0, le=8, description="Grade level (K=0, 1-8)"
    )
    reading_level: Optional[str] = Field(
        None, description="Reading level assessment"
    )
    preferred_topics: List[str] = Field(
        default_factory=list, description="Topics the child enjoys"
    )
    session_count: Optional[int] = Field(
        None, ge=0, description="Total number of reading sessions"
    )


class ReadingSession(BaseModel):
    """Metadata about a reading session."""

    story_title: Optional[str] = Field(None, description="Title of the story read")
    duration_seconds: Optional[int] = Field(
        None, ge=0, description="Session duration in seconds"
    )
    words_attempted: Optional[int] = Field(
        None, ge=0, description="Number of words the child attempted"
    )
    words_correct: Optional[int] = Field(
        None, ge=0, description="Number of words read correctly"
    )
    session_date: Optional[datetime] = Field(
        None, description="When the session occurred"
    )


# =============================================================================
# Custom Edge Types (Relationships in the knowledge graph)
# =============================================================================


class Struggle(BaseModel):
    """Represents a child's struggle with a concept.

    Tracks severity, frequency, and temporal trends.
    """

    severity: Optional[float] = Field(
        None,
        ge=0.0,
        le=1.0,
        description="How often they fail (0.0=rarely, 1.0=always)",
    )
    occurrence_count: Optional[int] = Field(
        None, ge=0, description="Total times this struggle was observed"
    )
    first_seen: Optional[datetime] = Field(
        None, description="When struggle was first observed"
    )
    last_seen: Optional[datetime] = Field(
        None, description="Most recent occurrence"
    )
    trend: Optional[TrendDirection] = Field(
        None, description="Is the child improving?"
    )
    context_words: List[str] = Field(
        default_factory=list,
        description="Words where this struggle was observed",
    )


class Mastery(BaseModel):
    """Represents a child's mastery of a concept."""

    confidence_score: Optional[float] = Field(
        None,
        ge=0.0,
        le=1.0,
        description="Confidence in mastery (0.0-1.0)",
    )
    mastery_date: Optional[datetime] = Field(
        None, description="When mastery was achieved"
    )
    reinforcement_count: Optional[int] = Field(
        None, ge=0, description="Times concept was reinforced after mastery"
    )
    demonstrated_in_words: List[str] = Field(
        default_factory=list, description="Words where mastery was demonstrated"
    )


class Confusion(BaseModel):
    """Represents confusion between two similar concepts.

    Example: Child confuses 'th' with 'd', or 'b' with 'd'
    """

    confusion_rate: Optional[float] = Field(
        None,
        ge=0.0,
        le=1.0,
        description="How often one is substituted for the other",
    )
    direction: Optional[str] = Field(
        None,
        description="Direction of confusion: 'th->d' means child says 'd' for 'th'",
    )
    context_words: List[str] = Field(
        default_factory=list, description="Words where confusion occurred"
    )
    last_occurred: Optional[datetime] = Field(
        None, description="When confusion last occurred"
    )


class LearnedFrom(BaseModel):
    """Tracks how a concept was successfully learned.

    Useful for understanding which teaching methods work for this child.
    """

    teaching_method: Optional[str] = Field(
        None,
        description="How it was taught: 'analogy', 'rule', 'blending', 'word_supply'",
    )
    anchor_word: Optional[str] = Field(
        None, description="If analogy, what word was used as anchor"
    )
    taught_at: Optional[datetime] = Field(
        None, description="When the teaching occurred"
    )
    session_id: Optional[str] = Field(
        None, description="ID of the session where learning happened"
    )


class ParticipatedIn(BaseModel):
    """Links a child to a reading session."""

    role: Optional[str] = Field(
        None, description="Role in session: 'reader', 'listener'"
    )
    engagement_level: Optional[float] = Field(
        None,
        ge=0.0,
        le=1.0,
        description="How engaged the child was (0.0-1.0)",
    )


class RelatedTo(BaseModel):
    """Generic relationship between concepts.

    Used for connecting related phonemes, rules, etc.
    """

    relationship_type: Optional[str] = Field(
        None,
        description="Type: 'similar_sound', 'same_pattern', 'prerequisite'",
    )
    strength: Optional[float] = Field(
        None, ge=0.0, le=1.0, description="Strength of relationship"
    )


# =============================================================================
# Type dictionaries for Graphiti
# =============================================================================

# Entity types that can be extracted from episodes
ENTITY_TYPES = {
    "Phoneme": Phoneme,
    "ReadingRule": ReadingRule,
    "WordFamily": WordFamily,
    "Morpheme": Morpheme,
    "Child": Child,
    "ReadingSession": ReadingSession,
}

# Edge types that can connect entities
EDGE_TYPES = {
    "STRUGGLES_WITH": Struggle,
    "MASTERED": Mastery,
    "CONFUSED_WITH": Confusion,
    "LEARNED_FROM": LearnedFrom,
    "PARTICIPATED_IN": ParticipatedIn,
    "RELATED_TO": RelatedTo,
}

# Edge type map: defines which edge types can connect which entity types
EDGE_TYPE_MAP = {
    # Child relationships
    ("Child", "Phoneme"): ["STRUGGLES_WITH", "MASTERED"],
    ("Child", "ReadingRule"): ["STRUGGLES_WITH", "MASTERED"],
    ("Child", "WordFamily"): ["STRUGGLES_WITH", "MASTERED"],
    ("Child", "Morpheme"): ["STRUGGLES_WITH", "MASTERED"],
    ("Child", "ReadingSession"): ["PARTICIPATED_IN"],
    # Concept relationships
    ("Phoneme", "Phoneme"): ["CONFUSED_WITH", "RELATED_TO"],
    ("ReadingRule", "ReadingRule"): ["RELATED_TO"],
    ("WordFamily", "ReadingRule"): ["RELATED_TO"],
    ("Morpheme", "ReadingRule"): ["RELATED_TO"],
    # Learning relationships
    ("Child", "Child"): [],  # Future: peer learning
    # Generic fallback for entity extraction
    ("Entity", "Entity"): ["LEARNED_FROM", "RELATED_TO"],
}


__all__ = [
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
