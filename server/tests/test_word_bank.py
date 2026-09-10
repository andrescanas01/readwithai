"""Unit tests for the word_bank module."""


from app.word_bank import (
    extract_story_words,
    normalize_word_list,
    add_words_to_knowledge_base,
    process_story_completion,
)


class TestNormalizeWordList:
    """Tests for the normalize_word_list helper."""

    def test_basic_cleanup(self):
        assert normalize_word_list(["Cat", "Dog"]) == ["cat", "dog"]

    def test_trims_whitespace(self):
        assert normalize_word_list(["  hello  ", "\tworld\n"]) == ["hello", "world"]

    def test_strips_trailing_punctuation(self):
        assert normalize_word_list(["the.", "cat,", "dog!", "fish?"]) == [
            "the",
            "cat",
            "dog",
            "fish",
        ]

    def test_strips_leading_punctuation(self):
        assert normalize_word_list(["—word", "(hello)", "...foo"]) == [
            "word",
            "hello",
            "foo",
        ]

    def test_preserves_contractions(self):
        assert normalize_word_list(["don't", "I'm", "she'll"]) == [
            "don't",
            "i'm",
            "she'll",
        ]

    def test_preserves_hyphenated_words(self):
        assert normalize_word_list(["ice-cream", "self-serve"]) == [
            "ice-cream",
            "self-serve",
        ]

    def test_drops_empty_strings(self):
        assert normalize_word_list(["", "  ", "the", ""]) == ["the"]

    def test_drops_pure_numbers(self):
        assert normalize_word_list(["123", "42", "cat"]) == ["cat"]

    def test_drops_pure_punctuation(self):
        assert normalize_word_list(["...", "!!!", "cat"]) == ["cat"]

    def test_dedupes_preserving_order(self):
        assert normalize_word_list(["the", "cat", "the", "dog", "cat"]) == [
            "the",
            "cat",
            "dog",
        ]

    def test_dedupes_after_normalization(self):
        # "Cat" and "cat." both normalize to "cat"
        assert normalize_word_list(["Cat", "cat.", "CAT"]) == ["cat"]

    def test_handles_unicode_dashes(self):
        assert normalize_word_list(["—hello", "–world", "…test"]) == [
            "hello",
            "world",
            "test",
        ]

    def test_strips_outer_quotes(self):
        assert normalize_word_list(['"hello"', "'world'"]) == ["hello", "world"]

    def test_skips_non_strings(self):
        # type: ignore so the test exercises defensive behavior
        assert normalize_word_list(["cat", None, 42, "dog"]) == ["cat", "dog"]  # type: ignore

    def test_empty_input(self):
        assert normalize_word_list([]) == []


class TestExtractStoryWords:
    """Tests for the extract_story_words function."""

    def test_basic_extraction(self):
        """Test basic word extraction from simple text."""
        content = "The cat sat on the mat."
        words = extract_story_words(content)

        assert words == ["cat", "mat", "on", "sat", "the"]

    def test_removes_duplicates(self):
        """Test that duplicate words are removed."""
        content = "The cat and the dog and the bird."
        words = extract_story_words(content)

        assert words == ["and", "bird", "cat", "dog", "the"]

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

        assert words == ["brown", "fox", "jumps", "quick", "the"]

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

        assert words == ["first", "line", "second", "third"]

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

        assert words == [
            "a",
            "and",
            "bunny",
            "burrow",
            "clover",
            "curious",
            "exploring",
            "flopsy",
            "garden",
            "greeting",
            "her",
            "hopped",
            "ladybugs",
            "loved",
            "morning",
            "named",
            "of",
            "once",
            "out",
            "she",
            "sniffing",
            "sunny",
            "sweet",
            "the",
            "upon",
        ]


class TestAddWordsToKnowledgeBase:
    """Tests for the add_words_to_knowledge_base function."""

    def test_adds_words(self, sample_user):
        """Test adding words to a user's knowledge base."""
        words = ["apple", "banana", "cherry"]
        count = add_words_to_knowledge_base(sample_user.id, words)

        assert count == 3
        from app import models

        assert models.get_known_words(sample_user.id) == words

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

        with models.get_db() as conn:
            rows = conn.execute(
                "SELECT word, source FROM known_words WHERE user_id = ? ORDER BY word",
                (sample_user.id,),
            ).fetchall()
        assert [(row["word"], row["source"]) for row in rows] == [
            ("test", "story_completion"),
            ("word", "story_completion"),
        ]


class TestProcessStoryCompletion:
    """Tests for the process_story_completion function."""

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
        assert result == {"words_added": 5, "total_story_words": 6}

        from app import models
        known = models.get_known_words(sample_user_with_words.id)
        assert known == [
            "bunny",
            "cat",
            "dog",
            "fence",
            "happy",
            "jumped",
            "mat",
            "on",
            "over",
            "run",
            "sat",
            "see",
            "the",
        ]

    def test_empty_story(self, sample_user):
        """Test with empty story content."""
        result = process_story_completion(sample_user.id, "")

        assert result["words_added"] == 0
        assert result["total_story_words"] == 0
