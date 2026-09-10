"""Unit tests for the animation_generator module."""

import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.animation_generator import AnimationGenerator


class TestAnimationGenerator:
    """Tests for the AnimationGenerator class."""

    def test_generate_motion_prompt_with_action_words(self):
        """Test motion prompt generation with action keywords."""
        generator = AnimationGenerator(api_key="fake-key")

        prompt = generator._generate_motion_prompt(
            "The bunny hopped and jumped through the garden."
        )

        motion_line = next(
            line.strip() for line in prompt.splitlines()
            if "Gentle motion showing:" in line
        )
        assert motion_line == "- Gentle motion showing: hop, jump"
        assert "children" in prompt.lower()
        assert "gentle" in prompt.lower()

    def test_generate_motion_prompt_without_action_words(self):
        """Test motion prompt generation without action keywords."""
        generator = AnimationGenerator(api_key="fake-key")

        prompt = generator._generate_motion_prompt(
            "The sun was shining brightly."
        )

        assert "- Subtle ambient motion with gentle breathing effect" in prompt

    def test_generate_motion_prompt_truncates_long_text(self):
        """Test that very long text is truncated in the prompt."""
        generator = AnimationGenerator(api_key="fake-key")

        long_text = "A very long story. " * 100
        prompt = generator._generate_motion_prompt(long_text)

        context_line = next(
            line for line in prompt.splitlines() if line.startswith("Scene context:")
        )
        assert context_line == f"Scene context: {long_text[:200]}"

    @pytest.mark.asyncio
    async def test_animate_no_api_key(self):
        """Test that animation fails gracefully without API key."""
        generator = AnimationGenerator(api_key=None)

        result = await generator.animate_illustration(
            image_path="/fake/path.png",
            page_text="Test text",
        )

        assert result is None

    @pytest.mark.asyncio
    async def test_animate_missing_image_file(self):
        """Test that animation fails when image doesn't exist."""
        generator = AnimationGenerator(api_key="fake-key")

        result = await generator.animate_illustration(
            image_path="/nonexistent/image.png",
            page_text="Test text",
        )

        assert result is None

    @pytest.mark.asyncio
    async def test_animate_illustration_no_video_returned(self):
        """Test animation when API returns empty response."""
        # Create a temporary image file
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            f.write(b"fake png data")
            temp_image_path = f.name

        try:
            # Mock client that returns empty response
            mock_operation = MagicMock()
            mock_operation.done = True
            mock_operation.response = MagicMock()
            mock_operation.response.generated_videos = []  # No videos

            mock_client = MagicMock()
            mock_client.models.generate_videos.return_value = mock_operation
            mock_client.operations.get.return_value = mock_operation

            generator = AnimationGenerator(api_key="fake-key")
            generator._client = mock_client

            result = await generator.animate_illustration(
                image_path=temp_image_path,
                page_text="The bunny hopped.",
                duration_seconds=5,
            )

            assert result is None
            mock_client.models.generate_videos.assert_called_once()
            call = mock_client.models.generate_videos.call_args
            assert call.kwargs["config"].duration_seconds == 4

        finally:
            Path(temp_image_path).unlink(missing_ok=True)

    @pytest.mark.asyncio
    async def test_animate_handles_graceful_failure(self):
        """Test that animation handles failures gracefully without crashing."""
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            f.write(b"fake png data")
            temp_image_path = f.name

        try:
            generator = AnimationGenerator(api_key="fake-key")

            # Force an error by setting a broken client
            mock_client = MagicMock()
            mock_client.models.generate_videos.side_effect = Exception("API Error")
            generator._client = mock_client

            # This should return None, not raise an exception
            result = await generator.animate_illustration(
                image_path=temp_image_path,
                page_text="Test",
                duration_seconds=5,
            )

            assert result is None

        finally:
            Path(temp_image_path).unlink(missing_ok=True)

    @pytest.mark.asyncio
    async def test_close_releases_resources(self):
        """Test that close properly releases resources."""
        mock_client = MagicMock()
        mock_client.aio.aclose = AsyncMock()

        generator = AnimationGenerator(api_key="fake-key")
        generator._client = mock_client

        await generator.close()

        mock_client.aio.aclose.assert_called_once()
        assert generator._client is None


class TestMotionPromptGeneration:
    """Detailed tests for motion prompt generation logic."""

    @pytest.fixture
    def generator(self):
        """Create a generator instance."""
        return AnimationGenerator(api_key="fake-key")

    def test_motion_hints_are_deterministic_and_limited_to_three(self, generator):
        """Test deterministic keyword order and the three-action prompt limit."""
        prompt = generator._generate_motion_prompt(
            "The bunny can hop, jump, run, and walk."
        )
        motion_line = next(
            line.strip() for line in prompt.splitlines()
            if "Gentle motion showing:" in line
        )
        assert motion_line == "- Gentle motion showing: hop, jump, run"

    def test_child_friendly_motion_guardrails_are_all_present(self, generator):
        """Protect every motion-safety instruction used for young readers."""
        prompt = generator._generate_motion_prompt("Any text here.")

        required_guardrails = {
            "Animate this children's book illustration with gentle, child-friendly motion.",
            "- Smooth, slow movements suitable for young children",
            "- Camera stays mostly static with subtle drift",
            "- Natural, calming animation tempo",
            "- Characters move in a friendly, non-startling way",
            "- Duration: short loop-friendly animation",
        }
        assert required_guardrails.issubset(set(prompt.splitlines()))
