"""Tests for the personalized memory system.

These tests verify the schema definitions and client behavior.
Integration tests require Neo4j to be running.
"""

import pytest
from datetime import datetime
from typing import List
from unittest.mock import AsyncMock, MagicMock, patch

from app.memory.schema import (
    Child,
    Confusion,
    EDGE_TYPE_MAP,
    EDGE_TYPES,
    ENTITY_TYPES,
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
from app.memory.graphiti_client import ReadingTutorMemory


class TestSchemaEntities:
    """Test that entity schemas are properly defined."""

    def test_phoneme_entity(self):
        """Test Phoneme entity creation."""
        phoneme = Phoneme(
            ipa_symbol="/θ/",
            graphemes=["th"],
            category=PhonemeCategory.DIGRAPH,
            difficulty_tier=4,
            example_words=["the", "this", "that"],
        )
        assert phoneme.ipa_symbol == "/θ/"
        assert phoneme.graphemes == ["th"]
        assert phoneme.category == PhonemeCategory.DIGRAPH
        assert phoneme.difficulty_tier == 4

    def test_phoneme_optional_fields(self):
        """Test Phoneme with minimal fields."""
        phoneme = Phoneme()
        assert phoneme.ipa_symbol is None
        assert phoneme.graphemes == []
        assert phoneme.category is None

    def test_reading_rule_entity(self):
        """Test ReadingRule entity creation."""
        rule = ReadingRule(
            name="silent_e",
            kid_friendly_explanation="Magic E makes the vowel say its name!",
            example_words=["make", "bike", "home"],
            prerequisite_rules=["short_vowels"],
        )
        assert rule.name == "silent_e"
        assert "Magic E" in rule.kid_friendly_explanation
        assert len(rule.example_words) == 3

    def test_word_family_entity(self):
        """Test WordFamily entity creation."""
        family = WordFamily(
            pattern="-at",
            common_words=["cat", "sat", "mat", "hat", "bat"],
            related_rules=["short_a"],
        )
        assert family.pattern == "-at"
        assert "cat" in family.common_words

    def test_morpheme_entity(self):
        """Test Morpheme entity creation."""
        morpheme = Morpheme(
            morpheme="un-",
            morpheme_type="prefix",
            meaning="not",
            kid_friendly_meaning="means NOT, like unhappy means NOT happy",
        )
        assert morpheme.morpheme == "un-"
        assert morpheme.morpheme_type == "prefix"

    def test_child_entity(self):
        """Test Child entity creation."""
        child = Child(
            display_name="Alex",
            grade_level=2,
            reading_level="1.5",
            preferred_topics=["animals", "adventure"],
            session_count=15,
        )
        assert child.display_name == "Alex"
        assert child.grade_level == 2
        assert "animals" in child.preferred_topics

    def test_reading_session_entity(self):
        """Test ReadingSession entity creation."""
        session = ReadingSession(
            story_title="The Magic Tree",
            duration_seconds=300,
            words_attempted=50,
            words_correct=42,
            session_date=datetime.now(),
        )
        assert session.story_title == "The Magic Tree"
        assert session.words_correct == 42


class TestSchemaEdges:
    """Test that edge (relationship) schemas are properly defined."""

    def test_struggle_edge(self):
        """Test Struggle edge creation."""
        struggle = Struggle(
            severity=0.7,
            occurrence_count=5,
            first_seen=datetime(2025, 1, 1),
            last_seen=datetime(2025, 2, 4),
            trend=TrendDirection.IMPROVING,
            context_words=["the", "this", "that"],
        )
        assert struggle.severity == 0.7
        assert struggle.trend == TrendDirection.IMPROVING
        assert len(struggle.context_words) == 3

    def test_mastery_edge(self):
        """Test Mastery edge creation."""
        mastery = Mastery(
            confidence_score=0.95,
            mastery_date=datetime(2025, 2, 1),
            reinforcement_count=3,
            demonstrated_in_words=["cat", "sat", "mat"],
        )
        assert mastery.confidence_score == 0.95
        assert mastery.reinforcement_count == 3

    def test_confusion_edge(self):
        """Test Confusion edge creation."""
        confusion = Confusion(
            confusion_rate=0.6,
            direction="th->d",
            context_words=["the", "this"],
            last_occurred=datetime.now(),
        )
        assert confusion.direction == "th->d"
        assert confusion.confusion_rate == 0.6

    def test_learned_from_edge(self):
        """Test LearnedFrom edge creation."""
        learned = LearnedFrom(
            teaching_method="analogy",
            anchor_word="cat",
            taught_at=datetime.now(),
            session_id="session_123",
        )
        assert learned.teaching_method == "analogy"
        assert learned.anchor_word == "cat"


class TestSchemaTypeDictionaries:
    """Test the type dictionaries for Graphiti integration."""

    def test_entity_types_complete(self):
        """Test that all entity types are in the dictionary."""
        expected_entities = [
            "Phoneme",
            "ReadingRule",
            "WordFamily",
            "Morpheme",
            "Child",
            "ReadingSession",
        ]
        for entity in expected_entities:
            assert entity in ENTITY_TYPES, f"Missing entity type: {entity}"

    def test_edge_types_complete(self):
        """Test that all edge types are in the dictionary."""
        expected_edges = [
            "STRUGGLES_WITH",
            "MASTERED",
            "CONFUSED_WITH",
            "LEARNED_FROM",
            "PARTICIPATED_IN",
            "RELATED_TO",
        ]
        for edge in expected_edges:
            assert edge in EDGE_TYPES, f"Missing edge type: {edge}"

    def test_edge_type_map_has_child_relationships(self):
        """Test that child relationships are properly mapped."""
        child_relationships = [
            ("Child", "Phoneme"),
            ("Child", "ReadingRule"),
            ("Child", "WordFamily"),
            ("Child", "Morpheme"),
            ("Child", "ReadingSession"),
        ]
        for relationship in child_relationships:
            assert relationship in EDGE_TYPE_MAP, f"Missing relationship: {relationship}"


class TestEnums:
    """Test enum definitions."""

    def test_phoneme_categories(self):
        """Test PhonemeCategory enum values."""
        assert PhonemeCategory.DIGRAPH.value == "digraph"
        assert PhonemeCategory.BLEND.value == "blend"
        assert PhonemeCategory.VOWEL_TEAM.value == "vowel_team"

    def test_trend_directions(self):
        """Test TrendDirection enum values."""
        assert TrendDirection.IMPROVING.value == "improving"
        assert TrendDirection.DECLINING.value == "declining"
        assert TrendDirection.STABLE.value == "stable"
        assert TrendDirection.NEW.value == "new"

    def test_mastery_levels(self):
        """Test MasteryLevel enum values."""
        assert MasteryLevel.MASTERED.value == "mastered"
        assert MasteryLevel.LEARNING.value == "learning"
        assert MasteryLevel.NEEDS_PRACTICE.value == "needs_practice"


class TestReadingTutorMemoryClient:
    """Test the ReadingTutorMemory client (with mocking)."""

    @pytest.fixture
    def mock_graphiti(self):
        """Create a mock Graphiti client."""
        mock = MagicMock()
        mock.add_episode = AsyncMock()
        mock.search = AsyncMock(return_value=[])
        mock.close = AsyncMock()
        return mock

    @pytest.fixture
    def memory_client(self, mock_graphiti):
        """Create a memory client with mocked Graphiti."""
        client = ReadingTutorMemory()
        client._client = mock_graphiti
        client._initialized = True
        return client

    @pytest.mark.asyncio
    async def test_log_reading_attempt_correct(self, memory_client, mock_graphiti):
        """Test logging a correct reading attempt."""
        await memory_client.log_reading_attempt(
            child_id="child_123",
            target_word="cat",
            transcription="cat",
            is_correct=True,
            phonemes_involved=["k", "æ", "t"],
            story_title="The Cat Story",
        )

        mock_graphiti.add_episode.assert_called_once()
        call_kwargs = mock_graphiti.add_episode.call_args.kwargs
        assert "cat" in call_kwargs["episode_body"]
        assert "correct" in call_kwargs["episode_body"]

    @pytest.mark.asyncio
    async def test_log_reading_attempt_struggle(self, memory_client, mock_graphiti):
        """Test logging a struggled reading attempt."""
        await memory_client.log_reading_attempt(
            child_id="child_123",
            target_word="the",
            transcription="da",
            is_correct=False,
            phonemes_involved=["th"],
        )

        mock_graphiti.add_episode.assert_called_once()
        call_kwargs = mock_graphiti.add_episode.call_args.kwargs
        assert "struggled" in call_kwargs["episode_body"]
        assert "da" in call_kwargs["episode_body"]

    @pytest.mark.asyncio
    async def test_log_phoneme_struggle(self, memory_client, mock_graphiti):
        """Test logging a phoneme struggle."""
        await memory_client.log_phoneme_struggle(
            child_id="child_123",
            phoneme="th",
            substitution="d",
            word_context="the",
        )

        mock_graphiti.add_episode.assert_called_once()
        call_kwargs = mock_graphiti.add_episode.call_args.kwargs
        assert "th" in call_kwargs["episode_body"]
        assert "'d'" in call_kwargs["episode_body"]

    @pytest.mark.asyncio
    async def test_log_rule_application_success(self, memory_client, mock_graphiti):
        """Test logging successful rule application."""
        await memory_client.log_rule_application(
            child_id="child_123",
            rule_name="silent_e",
            word="make",
            was_successful=True,
            teaching_method="analogy",
        )

        mock_graphiti.add_episode.assert_called_once()
        call_kwargs = mock_graphiti.add_episode.call_args.kwargs
        assert "silent_e" in call_kwargs["episode_body"]
        assert "successfully applied" in call_kwargs["episode_body"]

    @pytest.mark.asyncio
    async def test_log_teaching_intervention(self, memory_client, mock_graphiti):
        """Test logging a teaching intervention."""
        await memory_client.log_teaching_intervention(
            child_id="child_123",
            tool_name="model_blending_assist",
            target_word="through",
            was_effective=True,
        )

        mock_graphiti.add_episode.assert_called_once()
        call_kwargs = mock_graphiti.add_episode.call_args.kwargs
        assert "model_blending_assist" in call_kwargs["episode_body"]
        assert "through" in call_kwargs["episode_body"]

    @pytest.mark.asyncio
    async def test_log_session_summary(self, memory_client, mock_graphiti):
        """Test logging a session summary."""
        await memory_client.log_session_summary(
            child_id="child_123",
            session_id="sess_001",
            story_title="The Big Adventure",
            words_attempted=50,
            words_correct=40,
            duration_seconds=300,
            struggles=["th sounds", "silent_e"],
            successes=["short vowels", "-at family"],
        )

        mock_graphiti.add_episode.assert_called_once()
        call_kwargs = mock_graphiti.add_episode.call_args.kwargs
        assert "The Big Adventure" in call_kwargs["episode_body"]
        assert "80.0%" in call_kwargs["episode_body"]  # accuracy

    @pytest.mark.asyncio
    async def test_get_child_context_empty(self, memory_client, mock_graphiti):
        """Test getting context when no data exists."""
        mock_graphiti.search.return_value = []

        results = await memory_client.get_child_context("child_123")

        assert results == []
        mock_graphiti.search.assert_called_once()

    @pytest.mark.asyncio
    async def test_get_tutor_context(self, memory_client, mock_graphiti):
        """Test getting complete tutor context."""
        # Mock search results
        mock_edge = MagicMock()
        mock_edge.fact = "Child struggles with 'th' sounds"
        mock_graphiti.search.return_value = [mock_edge]

        context = await memory_client.get_tutor_context(
            "child_123", current_word="the"
        )

        # Should have called search multiple times (struggles, mastery, word context)
        assert mock_graphiti.search.call_count >= 2

    @pytest.mark.asyncio
    async def test_uninitialized_client_raises(self):
        """Test that uninitialized client raises error."""
        client = ReadingTutorMemory()
        # Not initialized

        with pytest.raises(RuntimeError, match="not initialized"):
            await client.log_reading_attempt(
                child_id="child_123",
                target_word="cat",
                transcription="cat",
                is_correct=True,
            )


class TestTrendAnalysis:
    """Test learning trend analysis."""

    @pytest.fixture
    def memory_client_with_trends(self, mock_graphiti):
        """Create memory client with trend-related mocks."""
        mock = MagicMock()
        mock.add_episode = AsyncMock()
        mock.search = AsyncMock()
        mock.close = AsyncMock()

        client = ReadingTutorMemory()
        client._client = mock
        client._initialized = True
        return client, mock

    @pytest.fixture
    def mock_graphiti(self):
        return MagicMock()

    @pytest.mark.asyncio
    async def test_trend_improving(self, memory_client_with_trends):
        """Test detection of improving trend."""
        client, mock = memory_client_with_trends

        # Mock edges showing improvement
        edges = []
        for fact in ["improved on th sounds", "mastered the word", "success with th"]:
            edge = MagicMock()
            edge.fact = fact
            edges.append(edge)
        mock.search.return_value = edges

        trend = await client.get_learning_trend("child_123", "th sounds")
        assert trend == TrendDirection.IMPROVING

    @pytest.mark.asyncio
    async def test_trend_declining(self, memory_client_with_trends):
        """Test detection of declining trend."""
        client, mock = memory_client_with_trends

        edges = []
        for fact in ["struggled with th", "difficulty reading", "failed attempt"]:
            edge = MagicMock()
            edge.fact = fact
            edges.append(edge)
        mock.search.return_value = edges

        trend = await client.get_learning_trend("child_123", "th sounds")
        assert trend == TrendDirection.DECLINING

    @pytest.mark.asyncio
    async def test_trend_new_insufficient_data(self, memory_client_with_trends):
        """Test NEW trend when insufficient data."""
        client, mock = memory_client_with_trends

        # Only one result - not enough data
        edge = MagicMock()
        edge.fact = "first attempt"
        mock.search.return_value = [edge]

        trend = await client.get_learning_trend("child_123", "th sounds")
        assert trend == TrendDirection.NEW
