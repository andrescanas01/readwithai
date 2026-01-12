"""Unit tests for illustration-related modules.

Tests cover:
- story_pages.py - page splitting logic
- media_storage.py - file storage operations
- illustration_generator.py - image generation (mocked)
"""

import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.story_pages import split_story_into_pages, get_page_summary
from app import media_storage
from app.illustration_generator import IllustrationGenerator


class TestSplitStoryIntoPages:
    """Tests for the split_story_into_pages function."""

    def test_basic_split(self):
        """Test basic story splitting."""
        content = "First sentence. Second sentence. Third sentence."
        pages = split_story_into_pages(content, words_per_page=4)

        assert len(pages) >= 1
        for page in pages:
            assert "page_number" in page
            assert "text" in page
            assert "word_count" in page

    def test_preserves_sentence_boundaries(self):
        """Test that sentences are not split mid-sentence."""
        content = "The quick brown fox jumps. Over the lazy dog it leaps."
        pages = split_story_into_pages(content, words_per_page=6)

        # Each page should end with a complete sentence
        for page in pages:
            text = page["text"]
            assert text.endswith(".") or text.endswith("!") or text.endswith("?")

    def test_page_numbering(self):
        """Test that pages are numbered sequentially starting from 1."""
        content = "Page one content. Page two content. Page three content."
        pages = split_story_into_pages(content, words_per_page=3)

        for i, page in enumerate(pages):
            assert page["page_number"] == i + 1

    def test_word_count_accuracy(self):
        """Test that word counts are accurate."""
        content = "One two three four five."
        pages = split_story_into_pages(content, words_per_page=10)

        assert len(pages) == 1
        assert pages[0]["word_count"] == 5

    def test_empty_content(self):
        """Test with empty content."""
        assert split_story_into_pages("") == []
        assert split_story_into_pages("   ") == []

    def test_single_sentence(self):
        """Test with a single sentence."""
        content = "Just one sentence here."
        pages = split_story_into_pages(content, words_per_page=2)

        # Should still create at least one page
        assert len(pages) >= 1
        assert pages[0]["word_count"] == 4

    def test_long_story(self):
        """Test with longer content."""
        content = (
            "Once upon a sunny morning, a curious bunny named Flopsy hopped "
            "out of her burrow. She loved exploring the garden, sniffing the "
            "sweet clover and greeting ladybugs. Today, Flopsy wanted to find "
            "the tallest sunflower so she could see the whole meadow."
        )
        pages = split_story_into_pages(content, words_per_page=20)

        assert len(pages) > 1
        total_words = sum(p["word_count"] for p in pages)
        assert total_words > 40

    def test_respects_words_per_page(self):
        """Test that pages respect the words_per_page limit where possible."""
        content = "Word one. Word two. Word three. Word four. Word five."
        pages = split_story_into_pages(content, words_per_page=4)

        # Most pages should be close to the target (allowing for sentence boundaries)
        for page in pages[:-1]:  # Except last page
            assert page["word_count"] <= 6  # Some flexibility for sentences


class TestGetPageSummary:
    """Tests for the get_page_summary function."""

    def test_short_text(self):
        """Test with text shorter than max_words."""
        text = "A short text"
        summary = get_page_summary(text, max_words=10)
        assert summary == text

    def test_long_text_truncated(self):
        """Test that long text is truncated with ellipsis."""
        text = "This is a much longer piece of text that should be truncated"
        summary = get_page_summary(text, max_words=5)

        assert summary == "This is a much longer..."
        assert len(summary.split()) <= 6  # 5 words + ellipsis marker


class TestMediaStorage:
    """Tests for the media_storage module."""

    @pytest.fixture
    def temp_media_dir(self, monkeypatch):
        """Create temporary directories for media storage."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmppath = Path(tmpdir)
            illustrations_dir = tmppath / "illustrations"
            animations_dir = tmppath / "animations"
            illustrations_dir.mkdir()
            animations_dir.mkdir()

            monkeypatch.setattr(media_storage, "ILLUSTRATIONS_DIR", illustrations_dir)
            monkeypatch.setattr(media_storage, "ANIMATIONS_DIR", animations_dir)
            monkeypatch.setattr(media_storage, "MEDIA_DIR", tmppath)

            yield tmppath

    def test_save_illustration(self, temp_media_dir):
        """Test saving an illustration."""
        story_id = "test-story"
        page_number = 1
        image_bytes = b"fake png data"

        path = media_storage.save_illustration(story_id, page_number, image_bytes)

        assert Path(path).exists()
        assert Path(path).read_bytes() == image_bytes

    def test_get_illustration_path_exists(self, temp_media_dir):
        """Test getting path for existing illustration."""
        story_id = "test-story"
        page_number = 1
        image_bytes = b"fake png data"

        # Save first
        media_storage.save_illustration(story_id, page_number, image_bytes)

        # Get path
        path = media_storage.get_illustration_path(story_id, page_number)
        assert path is not None
        assert Path(path).exists()

    def test_get_illustration_path_not_exists(self, temp_media_dir):
        """Test getting path for non-existent illustration."""
        path = media_storage.get_illustration_path("nonexistent", 999)
        assert path is None

    def test_get_illustration_url(self, temp_media_dir):
        """Test getting URL for illustration."""
        story_id = "test-story"
        page_number = 2
        image_bytes = b"fake png data"

        # Save first
        media_storage.save_illustration(story_id, page_number, image_bytes)

        # Get URL
        url = media_storage.get_illustration_url(story_id, page_number)
        assert url == f"/api/illustrations/{story_id}/{page_number}"

    def test_save_animation(self, temp_media_dir):
        """Test saving an animation."""
        story_id = "test-story"
        page_number = 1
        video_bytes = b"fake mp4 data"

        path = media_storage.save_animation(story_id, page_number, video_bytes)

        assert Path(path).exists()
        assert Path(path).read_bytes() == video_bytes

    def test_get_animation_path(self, temp_media_dir):
        """Test getting path for existing animation."""
        story_id = "test-story"
        page_number = 1
        video_bytes = b"fake mp4 data"

        # Save first
        media_storage.save_animation(story_id, page_number, video_bytes)

        # Get path
        path = media_storage.get_animation_path(story_id, page_number)
        assert path is not None
        assert Path(path).exists()

    def test_delete_illustration(self, temp_media_dir):
        """Test deleting an illustration."""
        story_id = "test-story"
        page_number = 1
        image_bytes = b"fake png data"

        # Save first
        media_storage.save_illustration(story_id, page_number, image_bytes)
        assert media_storage.get_illustration_path(story_id, page_number) is not None

        # Delete
        result = media_storage.delete_illustration(story_id, page_number)
        assert result is True
        assert media_storage.get_illustration_path(story_id, page_number) is None

    def test_delete_nonexistent_illustration(self, temp_media_dir):
        """Test deleting non-existent illustration."""
        result = media_storage.delete_illustration("nonexistent", 999)
        assert result is False

    def test_delete_story_media(self, temp_media_dir):
        """Test deleting all media for a story."""
        story_id = "test-story"

        # Save multiple pages
        for i in range(1, 4):
            media_storage.save_illustration(story_id, i, b"png data")
            media_storage.save_animation(story_id, i, b"mp4 data")

        # Delete all
        result = media_storage.delete_story_media(story_id)

        assert result["illustrations_deleted"] == 3
        assert result["animations_deleted"] == 3

        # Verify all gone
        for i in range(1, 4):
            assert media_storage.get_illustration_path(story_id, i) is None
            assert media_storage.get_animation_path(story_id, i) is None

    def test_path_sanitization(self, temp_media_dir):
        """Test that story IDs are sanitized to prevent path traversal."""
        # Attempt path traversal
        malicious_id = "../../../etc/passwd"
        image_bytes = b"fake png data"

        path = media_storage.save_illustration(malicious_id, 1, image_bytes)

        # Path should be sanitized - no path traversal characters
        assert ".." not in path
        # The sanitized ID should only contain alphanumeric chars and hyphens
        filename = Path(path).name
        assert "/" not in filename
        assert "\\" not in filename


class TestIllustrationGenerator:
    """Tests for the IllustrationGenerator class."""

    def test_build_prompt(self):
        """Test prompt building."""
        generator = IllustrationGenerator(api_key="fake-key")
        prompt = generator._build_prompt(
            page_text="The bunny hopped through the garden.",
            story_title="Flopsy's Adventure",
            style="children's book cartoon",
        )

        assert "Flopsy's Adventure" in prompt
        assert "bunny hopped" in prompt
        assert "children" in prompt.lower()
        assert "cartoon" in prompt.lower()

    @pytest.mark.asyncio
    async def test_generate_illustration_no_api_key(self):
        """Test that generation fails gracefully without API key."""
        generator = IllustrationGenerator(api_key=None)
        result = await generator.generate_illustration(
            page_text="Test",
            story_title="Test",
        )
        assert result is None

    @pytest.mark.asyncio
    async def test_generate_illustration_mocked(self):
        """Test illustration generation with mocked Gemini API."""
        # Create fake image data
        fake_image_data = b"\x89PNG\r\n\x1a\n" + b"fake image data"

        # Mock the genai module
        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_part = MagicMock()
        mock_inline_data = MagicMock()
        mock_inline_data.data = fake_image_data
        mock_part.inline_data = mock_inline_data
        mock_response.parts = [mock_part]

        # Setup async mock
        mock_client.aio.models.generate_content = AsyncMock(return_value=mock_response)

        # Create generator with mocked client
        generator = IllustrationGenerator(api_key="fake-key")
        generator._client = mock_client

        result = await generator.generate_illustration(
            page_text="The bunny hopped.",
            story_title="Test Story",
        )

        assert result == fake_image_data

    @pytest.mark.asyncio
    async def test_generate_illustration_handles_error(self):
        """Test that errors are handled gracefully."""
        mock_client = MagicMock()
        mock_client.aio.models.generate_content = AsyncMock(
            side_effect=Exception("API Error")
        )

        generator = IllustrationGenerator(api_key="fake-key")
        generator._client = mock_client

        result = await generator.generate_illustration(
            page_text="Test",
            story_title="Test",
        )

        assert result is None
