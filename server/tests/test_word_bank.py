"""Unit tests for the word_bank module."""

import pytest

from app.word_bank import (
    extract_story_words,
    add_words_to_knowledge_base,
    process_story_completion,
)


class TestExtractStoryWords:
    """Tests for the extract_story_words function."""

    def test_basic_extraction(self):
        """Test basic word extraction from simple text."""
        content = "The cat sat on the mat."
        words = extract_story_words(content)

        assert "the" in words
        assert "cat" in words
        assert "sat" in words
        assert "on" in words
        assert "mat" in words

    def test_removes_duplicates(self):
        """Test that duplicate words are removed."""
        content = "The cat and the dog and the bird."
        words = extract_story_words(content)

        # Should only have one "the" and one "and"
        assert words.count("the") == 1
        assert words.count("and") == 1

    def test_handles_punctuation(self):
        """Test that punctuation is properly stripped."""
        content = "Hello! How are you? I'm fine, thanks."
        words = extract_story_words(content)

        assert "hello" in words
        assert "how" in words
        assert "you" in words
        assert "i'm" in words  # Contraction preserved
        assert "fine" in words
        assert "thanks" in words

    def test_preserves_contractions(self):
        """Test that contractions are preserved."""
        content = "I don't know if she'll come. It's a nice day."
        words = extract_story_words(content)

        assert "don't" in words
        assert "she'll" in words
        assert "it's" in words

    def test_preserves_hyphenated_words(self):
        """Test that hyphenated words are preserved."""
        content = "The ice-cream was self-serve at the drive-through."
        words = extract_story_words(content)

        assert "ice-cream" in words
        assert "self-serve" in words
        assert "drive-through" in words

    def test_lowercase_normalization(self):
        """Test that all words are lowercased."""
        content = "The QUICK Brown FOX jumps."
        words = extract_story_words(content)

        assert "the" in words
        assert "quick" in words
        assert "brown" in words
        assert "fox" in words
        assert "THE" not in words
        assert "QUICK" not in words

    def test_sorted_output(self):
        """Test that output is sorted alphabetically."""
        content = "zebra apple banana cat"
        words = extract_story_words(content)

        assert words == sorted(words)
        assert words[0] == "apple"
        assert words[-1] == "zebra"

    def test_handles_newlines(self):
        """Test that newlines are handled correctly."""
        content = "First line.\nSecond line.\nThird line."
        words = extract_story_words(content)

        assert "first" in words
        assert "second" in words
        assert "third" in words
        assert "line" in words

    def test_empty_input(self):
        """Test with empty input."""
        assert extract_story_words("") == []
        assert extract_story_words("   ") == []
        assert extract_story_words(None) == []  # type: ignore

    def test_numbers_excluded(self):
        """Test that pure numbers are excluded."""
        content = "I have 3 apples and 42 oranges."
        words = extract_story_words(content)

        assert "3" not in words
        assert "42" not in words
        assert "apples" in words
        assert "oranges" in words

    def test_special_punctuation(self):
        """Test handling of various punctuation marks."""
        content = '"Hello," said the rabbit... "How are you?"'
        words = extract_story_words(content)

        assert "hello" in words
        assert "said" in words
        assert "rabbit" in words
        assert "how" in words
        assert "you" in words

    def test_story_content(self):
        """Test with actual story-like content."""
        content = (
            "Once upon a sunny morning, a curious bunny named Flopsy hopped "
            "out of her burrow. She loved exploring the garden, sniffing the "
            "sweet clover and greeting ladybugs."
        )
        words = extract_story_words(content)

        assert "once" in words
        assert "bunny" in words
        assert "flopsy" in words
        assert "exploring" in words
        assert "ladybugs" in words
        assert len(words) > 15  # Should extract many words


class TestAddWordsToKnowledgeBase:
    """Tests for the add_words_to_knowledge_base function."""

    def test_adds_words(self, sample_user):
        """Test adding words to a user's knowledge base."""
        words = ["apple", "banana", "cherry"]
        count = add_words_to_knowledge_base(sample_user.id, words)

        assert count == 3

    def test_skips_duplicates(self, sample_user):
        """Test that duplicate words are skipped."""
        words1 = ["apple", "banana"]
        count1 = add_words_to_knowledge_base(sample_user.id, words1)
        assert count1 == 2

        # Add same words again plus one new
        words2 = ["apple", "banana", "cherry"]
        count2 = add_words_to_knowledge_base(sample_user.id, words2)
        assert count2 == 1  # Only cherry is new

    def test_empty_words_list(self, sample_user):
        """Test with empty words list."""
        count = add_words_to_knowledge_base(sample_user.id, [])
        assert count == 0

    def test_custom_source(self, sample_user):
        """Test adding words with custom source."""
        from app import models

        words = ["test", "word"]
        add_words_to_knowledge_base(
            sample_user.id, words, source="story_completion"
        )

        # Verify words were added (source is stored in DB but we just check existence)
        known = models.get_known_words(sample_user.id)
        assert "test" in known
        assert "word" in known


class TestProcessStoryCompletion:
    """Tests for the process_story_completion function."""

    def test_processes_story(self, sample_user):
        """Test processing a complete story."""
        story_content = "The cat sat on the mat. The dog ran fast."

        result = process_story_completion(sample_user.id, story_content)

        assert "words_added" in result
        assert "total_story_words" in result
        assert result["total_story_words"] > 0
        assert result["words_added"] <= result["total_story_words"]

    def test_returns_correct_counts(self, sample_user_with_words):
        """Test that counts are accurate with existing words."""
        # sample_user_with_words already has: the, cat, sat, on, mat, dog, run, see
        story_content = "The cat sat on the mat."  # All known words

        result = process_story_completion(sample_user_with_words.id, story_content)

        # All words in this story are already known
        # Words: the, cat, sat, on, mat (5 unique)
        assert result["total_story_words"] == 5
        assert result["words_added"] == 0  # All already known

    def test_adds_new_words(self, sample_user_with_words):
        """Test that new words are added."""
        # Add a story with some new words
        story_content = "The happy bunny jumped over the fence."

        result = process_story_completion(sample_user_with_words.id, story_content)

        # New words: happy, bunny, jumped, over, fence
        # Known: the
        assert result["words_added"] > 0

        # Verify new words are now in knowledge base
        from app import models
        known = models.get_known_words(sample_user_with_words.id)
        assert "bunny" in known
        assert "happy" in known

    def test_empty_story(self, sample_user):
        """Test with empty story content."""
        result = process_story_completion(sample_user.id, "")

        assert result["words_added"] == 0
        assert result["total_story_words"] == 0
