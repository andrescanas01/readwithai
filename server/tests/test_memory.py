"""Tests for the personalized memory system.

These tests verify the schema definitions and client behavior.
Integration tests require Neo4j to be running.
"""

import pytest
from unittest.mock import AsyncMock, MagicMock

from pydantic import ValidationError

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


class TestSchemaContracts:
    """Protect the exact Graphiti schema surface rather than Pydantic assignment."""

    def test_entity_and_edge_field_contracts(self):
        expected_fields = {
            Phoneme: ("ipa_symbol", "graphemes", "category", "difficulty_tier", "example_words"),
            ReadingRule: ("name", "kid_friendly_explanation", "example_words", "prerequisite_rules"),
            WordFamily: ("pattern", "common_words", "related_rules"),
            Morpheme: ("morpheme", "morpheme_type", "meaning", "kid_friendly_meaning"),
            Child: ("display_name", "grade_level", "reading_level", "preferred_topics", "session_count"),
            ReadingSession: ("story_title", "duration_seconds", "words_attempted", "words_correct", "session_date"),
            Struggle: ("severity", "occurrence_count", "first_seen", "last_seen", "trend", "context_words"),
            Mastery: ("confidence_score", "mastery_date", "reinforcement_count", "demonstrated_in_words"),
            Confusion: ("confusion_rate", "direction", "context_words", "last_occurred"),
            LearnedFrom: ("teaching_method", "anchor_word", "taught_at", "session_id"),
            ParticipatedIn: ("role", "engagement_level"),
            RelatedTo: ("relationship_type", "strength"),
        }

        assert {
            model: tuple(model.model_fields) for model in expected_fields
        } == expected_fields

    def test_bounded_fields_and_mutable_defaults_are_enforced(self):
        with pytest.raises(ValidationError):
            Phoneme(difficulty_tier=0)
        with pytest.raises(ValidationError):
            Phoneme(difficulty_tier=6)

        first = Phoneme()
        second = Phoneme()
        first.graphemes.append("th")
        assert first.graphemes == ["th"]
        assert second.graphemes == []

    def test_graphiti_registries_are_exact(self):
        assert ENTITY_TYPES == {
            "Phoneme": Phoneme,
            "ReadingRule": ReadingRule,
            "WordFamily": WordFamily,
            "Morpheme": Morpheme,
            "Child": Child,
            "ReadingSession": ReadingSession,
        }
        assert EDGE_TYPES == {
            "STRUGGLES_WITH": Struggle,
            "MASTERED": Mastery,
            "CONFUSED_WITH": Confusion,
            "LEARNED_FROM": LearnedFrom,
            "PARTICIPATED_IN": ParticipatedIn,
            "RELATED_TO": RelatedTo,
        }
        assert EDGE_TYPE_MAP == {
            ("Child", "Phoneme"): ["STRUGGLES_WITH", "MASTERED"],
            ("Child", "ReadingRule"): ["STRUGGLES_WITH", "MASTERED"],
            ("Child", "WordFamily"): ["STRUGGLES_WITH", "MASTERED"],
            ("Child", "Morpheme"): ["STRUGGLES_WITH", "MASTERED"],
            ("Child", "ReadingSession"): ["PARTICIPATED_IN"],
            ("Phoneme", "Phoneme"): ["CONFUSED_WITH", "RELATED_TO"],
            ("ReadingRule", "ReadingRule"): ["RELATED_TO"],
            ("WordFamily", "ReadingRule"): ["RELATED_TO"],
            ("Morpheme", "ReadingRule"): ["RELATED_TO"],
            ("Child", "Child"): [],
            ("Entity", "Entity"): ["LEARNED_FROM", "RELATED_TO"],
        }

    def test_persisted_enum_values_are_exact(self):
        assert {member.name: member.value for member in PhonemeCategory} == {
            "CONSONANT": "consonant",
            "VOWEL": "vowel",
            "DIGRAPH": "digraph",
            "BLEND": "blend",
            "VOWEL_TEAM": "vowel_team",
            "R_CONTROLLED": "r_controlled",
            "DIPHTHONG": "diphthong",
        }
        assert {member.name: member.value for member in TrendDirection} == {
            "IMPROVING": "improving",
            "STABLE": "stable",
            "DECLINING": "declining",
            "NEW": "new",
        }
        assert {member.name: member.value for member in MasteryLevel} == {
            "NOT_PRACTICED": "not_practiced",
            "NEEDS_PRACTICE": "needs_practice",
            "LEARNING": "learning",
            "MASTERED": "mastered",
        }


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
        mock_edge = MagicMock()
        mock_edge.fact = "Child struggles with 'th' sounds"
        mock_graphiti.search.return_value = [mock_edge]

        context = await memory_client.get_tutor_context(
            "child_123", current_word="the"
        )

        assert context == (
            "KNOWN STRUGGLES (from memory):\n"
            "- Child struggles with 'th' sounds\n\n"
            "MASTERED CONCEPTS (from memory):\n"
            "- Child struggles with 'th' sounds\n\n"
            "WORD CONTEXT ('the'):\n\n"
            "- Child struggles with 'th' sounds"
        )
        assert mock_graphiti.search.call_count == 3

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
