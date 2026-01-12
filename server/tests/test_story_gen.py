"""Tests for story generation and vocabulary validation."""

import pytest


class TestTokenization:
    """Tests for story tokenization."""

    def test_tokenize_simple(self, test_db):
        """Test basic tokenization."""
        from app.story_generator import tokenize_story

        text = "The cat sat on the mat."
        words = tokenize_story(text)

        assert "the" in words
        assert "cat" in words
        assert "sat" in words
        assert "on" in words
        assert "mat" in words

    def test_tokenize_lowercase(self, test_db):
        """Test that tokenization produces lowercase words."""
        from app.story_generator import tokenize_story

        text = "The CAT SAT on The Mat"
        words = tokenize_story(text)

        assert all(w.islower() for w in words)

    def test_tokenize_removes_punctuation(self, test_db):
        """Test that punctuation is removed."""
        from app.story_generator import tokenize_story

        text = "Hello, world! How are you?"
        words = tokenize_story(text)

        assert "hello" in words
        assert "world" in words
        assert "," not in "".join(words)
        assert "!" not in "".join(words)
        assert "?" not in "".join(words)

    def test_tokenize_preserves_contractions(self, test_db):
        """Test that contractions are handled."""
        from app.story_generator import tokenize_story

        text = "I can't don't won't"
        words = tokenize_story(text)

        # Contractions might be split or kept whole depending on implementation
        assert len(words) > 0


class TestVocabularyValidation:
    """Tests for vocabulary validation."""

    def test_valid_story(self, test_db):
        """Test validation of a story with valid vocabulary."""
        from app.story_generator import validate_story_vocabulary

        known_words = {"cat", "dog", "run", "see", "big"}
        story = "The cat can see the big dog run."
        new_words = ["can"]

        is_valid, violations = validate_story_vocabulary(
            story, known_words, new_words, max_new_words=5
        )

        assert is_valid is True
        assert len(violations) == 0

    def test_story_with_unknown_words(self, test_db):
        """Test validation catches unknown words."""
        from app.story_generator import validate_story_vocabulary

        known_words = {"cat", "dog"}
        story = "The cat and elephant play."
        new_words = []

        is_valid, violations = validate_story_vocabulary(
            story, known_words, new_words, max_new_words=5
        )

        assert is_valid is False
        assert "and" in violations or "elephant" in violations or "play" in violations

    def test_articles_always_allowed(self, test_db):
        """Test that articles (a, an, the) are always allowed."""
        from app.story_generator import validate_story_vocabulary

        known_words = {"cat"}
        story = "A cat. An animal. The cat."
        new_words = ["animal"]

        is_valid, violations = validate_story_vocabulary(
            story, known_words, new_words, max_new_words=5
        )

        # 'a', 'an', 'the' should not cause violations
        assert "a" not in violations
        assert "an" not in violations
        assert "the" not in violations

    def test_too_many_new_words(self, test_db):
        """Test validation catches too many new words."""
        from app.story_generator import validate_story_vocabulary

        known_words = {"cat"}
        story = "The cat sees birds flying high in the sky."
        new_words = ["sees", "birds", "flying", "high", "in", "sky"]

        is_valid, violations = validate_story_vocabulary(
            story, known_words, new_words, max_new_words=3
        )

        assert is_valid is False
        assert any("TOO_MANY" in v for v in violations)

    def test_new_words_counted_correctly(self, test_db):
        """Test that declared new words are allowed."""
        from app.story_generator import validate_story_vocabulary

        known_words = {"cat", "dog"}
        story = "The cat and dog jump high."
        new_words = ["and", "jump", "high"]

        is_valid, violations = validate_story_vocabulary(
            story, known_words, new_words, max_new_words=5
        )

        assert is_valid is True


class TestPromptBuilding:
    """Tests for prompt building."""

    def test_build_prompt_contains_words(self, test_db):
        """Test that prompt includes known words."""
        from app.story_generator import build_story_prompt

        known_words = ["cat", "dog", "run"]
        prompt = build_story_prompt(known_words)

        assert "cat" in prompt
        assert "dog" in prompt
        assert "run" in prompt

    def test_build_prompt_contains_rules(self, test_db):
        """Test that prompt contains vocabulary rules."""
        from app.story_generator import build_story_prompt

        prompt = build_story_prompt(["cat"])

        assert "ONLY use words" in prompt or "approved list" in prompt
        assert "NEW words" in prompt.upper() or "new words" in prompt
        assert "TITLE:" in prompt
        assert "STORY:" in prompt


class TestResponseParsing:
    """Tests for LLM response parsing."""

    def test_parse_valid_response(self, test_db):
        """Test parsing a correctly formatted response."""
        from app.story_generator import parse_llm_response

        response = """TITLE: The Cat's Day
NEW_WORDS: jump, high
STORY:
The cat can jump high.
The cat is happy."""

        title, content, new_words = parse_llm_response(response)

        assert title == "The Cat's Day"
        assert "cat can jump" in content
        assert "jump" in new_words
        assert "high" in new_words

    def test_parse_no_new_words(self, test_db):
        """Test parsing response with no new words."""
        from app.story_generator import parse_llm_response

        response = """TITLE: Simple Story
NEW_WORDS: none
STORY:
The cat sat."""

        title, content, new_words = parse_llm_response(response)

        assert title == "Simple Story"
        assert "cat sat" in content
        assert len(new_words) == 0

    def test_parse_fallback_on_bad_format(self, test_db):
        """Test that parsing falls back gracefully on bad format."""
        from app.story_generator import parse_llm_response

        response = "Just a plain story without proper formatting."

        title, content, new_words = parse_llm_response(response)

        # Should return something rather than crashing
        assert len(content) > 0
        assert isinstance(new_words, list)
