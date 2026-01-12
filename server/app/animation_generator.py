"""Animation generator module using Google Veo 2.

This module animates page illustrations using Veo 2's image-to-video
capability to create engaging animated visuals for story pages.
"""

from __future__ import annotations

import asyncio
import io
import logging
import os
import time
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# Model for video generation
VIDEO_MODEL = "veo-2.0-generate-001"


class AnimationGenerator:
    """Generates animations from illustrations using Veo 2.

    Uses Google's Veo 2 model to create short video animations
    from static illustrations, adding motion and life to story pages.
    """

    def __init__(self, api_key: Optional[str] = None):
        """Initialize the animation generator.

        Args:
            api_key: Gemini/Vertex AI API key. If not provided, reads from
                     GEMINI_API_KEY env var.
        """
        self.api_key = api_key or os.getenv("GEMINI_API_KEY")
        if not self.api_key:
            logger.warning(
                "GEMINI_API_KEY not set. Animation generation will fail."
            )
        self._client = None

    def _get_client(self):
        """Get or create the Gemini client."""
        if self._client is None:
            try:
                from google import genai
                from google.genai import types

                self._client = genai.Client(
                    api_key=self.api_key,
                    http_options=types.HttpOptions(api_version="v1alpha"),
                )
            except ImportError:
                logger.error(
                    "google-genai package not installed. "
                    "Run: uv add google-genai"
                )
                raise
        return self._client

    def _generate_motion_prompt(self, page_text: str) -> str:
        """Generate a motion prompt from page text.

        Analyzes the page content to create a prompt that describes
        appropriate motion for the animation.

        Args:
            page_text: The text content of the page.

        Returns:
            A motion description prompt for video generation.
        """
        # Extract key action words and subjects for motion
        action_keywords = [
            "hop", "jump", "run", "walk", "fly", "swim", "dance", "skip",
            "climb", "fall", "roll", "spin", "wave", "nod", "smile", "laugh",
            "explore", "discover", "find", "look", "see", "watch",
            "play", "bounce", "float", "drift", "sway", "wiggle",
        ]

        # Build motion description based on content
        text_lower = page_text.lower()

        motion_hints = []
        for keyword in action_keywords:
            if keyword in text_lower:
                motion_hints.append(keyword)

        if motion_hints:
            motion_desc = f"Gentle motion showing: {', '.join(motion_hints[:3])}"
        else:
            motion_desc = "Subtle ambient motion with gentle breathing effect"

        return f"""Animate this children's book illustration with gentle, child-friendly motion.

Scene context: {page_text[:200]}

Animation style:
- {motion_desc}
- Smooth, slow movements suitable for young children
- Camera stays mostly static with subtle drift
- Natural, calming animation tempo
- Characters move in a friendly, non-startling way
- Background elements have subtle ambient motion (leaves rustling, clouds drifting)
- Duration: short loop-friendly animation"""

    async def animate_illustration(
        self,
        image_path: str,
        page_text: str,
        duration_seconds: int = 5,
    ) -> Optional[bytes]:
        """Animate an illustration using Veo 2.

        Args:
            image_path: Path to the PNG illustration file.
            page_text: The text content for motion context.
            duration_seconds: Target animation duration (default 5s).

        Returns:
            MP4 video bytes if successful, None if generation fails.

        Note:
            Veo 2 generation can take 30-60 seconds. This method polls
            until completion or timeout.
        """
        if not self.api_key:
            logger.error("Cannot generate animation: GEMINI_API_KEY not set")
            return None

        if not Path(image_path).exists():
            logger.error(f"Image file not found: {image_path}")
            return None

        try:
            from google.genai import types

            client = self._get_client()
            motion_prompt = self._generate_motion_prompt(page_text)

            logger.info(f"Starting animation for: {image_path}")

            # Load the image
            image = types.Image.from_file(image_path)

            # Create video generation operation
            operation = client.models.generate_videos(
                model=VIDEO_MODEL,
                prompt=motion_prompt,
                image=image,
                config=types.GenerateVideosConfig(
                    number_of_videos=1,
                    duration_seconds=duration_seconds,
                    enhance_prompt=True,
                ),
            )

            # Poll for completion (Veo takes 30-60s typically)
            max_wait = 120  # 2 minutes max
            poll_interval = 5  # Check every 5 seconds
            elapsed = 0

            while not operation.done and elapsed < max_wait:
                logger.info(f"Animation in progress... ({elapsed}s elapsed)")
                await asyncio.sleep(poll_interval)
                elapsed += poll_interval
                operation = client.operations.get(operation)

            if not operation.done:
                logger.error("Animation generation timed out")
                return None

            # Extract video from response
            if (
                operation.response
                and operation.response.generated_videos
                and len(operation.response.generated_videos) > 0
            ):
                video = operation.response.generated_videos[0].video

                # Get video bytes
                if hasattr(video, "data"):
                    return video.data
                elif hasattr(video, "video_bytes"):
                    return video.video_bytes

                logger.warning("Video generated but could not extract bytes")
                return None

            logger.warning("No video in response")
            return None

        except Exception as e:
            logger.error(f"Animation generation failed: {e}")
            return None

    async def close(self):
        """Close the client and release resources."""
        if self._client is not None:
            try:
                await self._client.aio.aclose()
            except Exception:
                pass
            self._client = None


# Convenience function for one-off animation
async def animate_page_illustration(
    image_path: str,
    page_text: str,
    duration_seconds: int = 5,
    api_key: Optional[str] = None,
) -> Optional[bytes]:
    """Animate an illustration for a story page.

    This is a convenience function that creates a generator, generates
    the animation, and cleans up.

    Args:
        image_path: Path to the illustration PNG.
        page_text: The page text for motion context.
        duration_seconds: Target animation duration.
        api_key: Optional API key override.

    Returns:
        MP4 video bytes if successful, None otherwise.
    """
    generator = AnimationGenerator(api_key=api_key)
    try:
        return await generator.animate_illustration(
            image_path, page_text, duration_seconds
        )
    finally:
        await generator.close()
