"""Animation generator module using Google Veo 3.1.

This module animates page illustrations using Veo 3.1's image-to-video
capability to create engaging animated visuals for story pages.
"""

from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path
from typing import Optional, Union

from .logging_utils import log_sanitized_exception

logger = logging.getLogger(__name__)
_API_KEY_UNSET = object()

# Model for video generation
VIDEO_MODEL = "veo-3.1-generate-preview"


class AnimationGenerator:
    """Generates animations from illustrations using Veo 3.1.

    Uses Google's Veo 3.1 model to create short video animations
    from static illustrations, adding motion and life to story pages.
    """

    def __init__(self, api_key: str | None | object = _API_KEY_UNSET):
        """Initialize the animation generator.

        Args:
            api_key: Gemini/Vertex AI API key. If not provided, reads from
                     GEMINI_API_KEY env var.
        """
        self.api_key = os.getenv("GEMINI_API_KEY") if api_key is _API_KEY_UNSET else api_key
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
        image_source: str | bytes | None = None,
        page_text: str = "",
        duration_seconds: int = 4,
        *,
        image_path: str | None = None,
    ) -> Optional[bytes]:
        """Animate an illustration using Veo 3.1.

        Uses the provided illustration as the first frame for video generation,
        ensuring the animation starts from and maintains consistency with the
        original artwork.

        Args:
            image_source: Either a file path (str) to a PNG illustration or
                          raw image bytes. When bytes are provided, they should
                          be in PNG or JPEG format.
            image_path: Deprecated keyword alias for file-path callers.
            page_text: The text content for motion context.
            duration_seconds: Animation duration (4, 6, or 8 seconds, default 4).

        Returns:
            MP4 video bytes if successful, None if generation fails.

        Note:
            Veo 3.1 generation can take 30-60 seconds. This method polls
            until completion or timeout.
        """
        if not self.api_key:
            logger.error("Cannot generate animation: GEMINI_API_KEY not set")
            return None
        if image_source is None:
            image_source = image_path
        elif image_path is not None and image_path != image_source:
            logger.error("Conflicting image_source and image_path values")
            return None
        if image_source is None:
            logger.error("Cannot generate animation: image source not provided")
            return None

        try:
            from google.genai import types

            client = self._get_client()
            motion_prompt = self._generate_motion_prompt(page_text)

            # Load the image from either file path or bytes
            if isinstance(image_source, bytes):
                logger.info("Starting animation from image bytes")
                image_bytes = image_source
                mime_type = "image/png"  # Default assumption for bytes
            else:
                # Assume it's a file path - read the file as bytes
                file_path = Path(image_source)
                if not file_path.exists():
                    logger.error("Animation image file not found")
                    return None
                logger.info("Starting animation from image file")
                image_bytes = file_path.read_bytes()
                # Determine MIME type from extension
                ext = file_path.suffix.lower()
                mime_type = "image/jpeg" if ext in [".jpg", ".jpeg"] else "image/png"

            image = types.Image(image_bytes=image_bytes, mime_type=mime_type)

            # Create video generation operation
            # Veo 3.1 supports 4, 6, or 8 second durations
            valid_durations = [4, 6, 8]
            if duration_seconds not in valid_durations:
                logger.warning(
                    f"Invalid duration {duration_seconds}s, using 4s. "
                    f"Veo 3.1 supports: {valid_durations}"
                )
                duration_seconds = 4

            operation = client.models.generate_videos(
                model=VIDEO_MODEL,
                prompt=motion_prompt,
                image=image,
                config=types.GenerateVideosConfig(
                    aspect_ratio="16:9",
                    duration_seconds=duration_seconds,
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

            logger.info("Animation operation completed. Extracting video...")

            # Extract video from response
            if (
                operation.response
                and operation.response.generated_videos
                and len(operation.response.generated_videos) > 0
            ):
                generated_video = operation.response.generated_videos[0]
                video = generated_video.video

                # Try multiple ways to get video bytes
                video_bytes = None

                # Method 1: Direct data attribute
                if hasattr(video, "data") and video.data:
                    logger.info("Found video.data")
                    video_bytes = video.data

                # Method 2: video_bytes attribute
                if not video_bytes and hasattr(video, "video_bytes") and video.video_bytes:
                    logger.info("Found video.video_bytes")
                    video_bytes = video.video_bytes

                # Method 3: Raw bytes if video itself is bytes
                if not video_bytes and isinstance(video, bytes):
                    logger.info("Video is raw bytes")
                    video_bytes = video

                # Method 4: URI to download with redirect following
                if not video_bytes and hasattr(video, "uri") and video.uri:
                    logger.debug("Downloading generated video from provider URI")
                    import httpx
                    try:
                        async with httpx.AsyncClient(follow_redirects=True, timeout=60.0) as http_client:
                            # Add API key as header for authenticated download
                            headers = {"x-goog-api-key": self.api_key} if self.api_key else {}
                            resp = await http_client.get(video.uri, headers=headers)
                            if resp.status_code == 200:
                                video_bytes = resp.content
                                logger.info(f"Downloaded video from URI: {len(video_bytes)} bytes")
                            else:
                                logger.error(f"Failed to download video: HTTP {resp.status_code}")
                    except Exception as dl_err:
                        log_sanitized_exception(logger, "Video download failed", dl_err)

                if video_bytes:
                    logger.info(f"Successfully extracted video: {len(video_bytes)} bytes")
                    return video_bytes

                logger.warning("Video generated but provider returned no extractable bytes")
                return None

            logger.warning("Video generation response contained no video")
            return None

        except Exception as e:
            log_sanitized_exception(logger, "Animation generation failed", e)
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
    image_source: Union[str, bytes],
    page_text: str,
    duration_seconds: int = 4,
    api_key: Optional[str] = None,
) -> Optional[bytes]:
    """Animate an illustration for a story page.

    This is a convenience function that creates a generator, generates
    the animation, and cleans up.

    Args:
        image_source: Path to the illustration PNG or raw image bytes.
        page_text: The page text for motion context.
        duration_seconds: Target animation duration (4, 6, or 8 seconds).
        api_key: Optional API key override.

    Returns:
        MP4 video bytes if successful, None otherwise.
    """
    generator = AnimationGenerator() if api_key is None else AnimationGenerator(api_key=api_key)
    try:
        return await generator.animate_illustration(
            image_source, page_text, duration_seconds
        )
    finally:
        await generator.close()
