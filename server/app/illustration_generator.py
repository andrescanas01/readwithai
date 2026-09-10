"""Illustration generator module using Google Gemini 2.5 Flash.

This module generates cartoon-style illustrations for story pages
using Gemini's image generation capabilities (Nano Banana).
"""

from __future__ import annotations

import io
import logging
import os
from typing import Optional

from .logging_utils import log_sanitized_exception

logger = logging.getLogger(__name__)
_API_KEY_UNSET = object()

# Model for image generation (Gemini 2.5 Flash Image - "nano banana")
IMAGE_MODEL = "gemini-2.5-flash-image"


class IllustrationGenerator:
    """Generates illustrations for story pages using Gemini's image capabilities.

    Uses the Gemini 2.5 Flash model with image output modality to create
    consistent children's book style illustrations.
    """

    def __init__(self, api_key: str | None | object = _API_KEY_UNSET):
        """Initialize the illustration generator.

        Args:
            api_key: Gemini API key. If not provided, reads from GEMINI_API_KEY env var.
        """
        self.api_key = os.getenv("GEMINI_API_KEY") if api_key is _API_KEY_UNSET else api_key
        if not self.api_key:
            logger.warning(
                "GEMINI_API_KEY not set. Illustration generation will fail."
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
                    http_options=types.HttpOptions(api_version="v1beta"),
                )
            except ImportError:
                logger.error(
                    "google-genai package not installed. "
                    "Run: uv add google-genai"
                )
                raise
        return self._client

    def _build_prompt(
        self,
        page_text: str,
        story_title: str,
        style: str = "children's book cartoon",
    ) -> str:
        """Build the image generation prompt from page content.

        Args:
            page_text: The text content of the page to illustrate.
            story_title: The title of the story for context.
            style: The visual style for the illustration.

        Returns:
            A detailed prompt for image generation.
        """
        return f"""Create a {style} illustration for a children's reading book.

Story: "{story_title}"

Scene to illustrate:
{page_text}

Style requirements:
- Warm, inviting colors suitable for children
- Simple, clear shapes and forms
- Friendly, non-threatening characters
- Age-appropriate for early readers (ages 4-8)
- No text or words in the image
- Horizontal/landscape orientation
- Soft, rounded edges on characters and objects
- Clear focal point matching the main action in the text
- Background should complement but not distract from the main subject"""

    async def generate_illustration(
        self,
        page_text: str,
        story_title: str,
        style: str = "children's book cartoon",
    ) -> Optional[bytes]:
        """Generate an illustration for a story page.

        Args:
            page_text: The text content of the page to illustrate.
            story_title: The title of the story for context.
            style: The visual style for the illustration.

        Returns:
            PNG image bytes if successful, None if generation fails.
        """
        if not self.api_key:
            logger.error("Cannot generate illustration: GEMINI_API_KEY not set")
            return None

        try:
            from google.genai import types

            client = self._get_client()
            prompt = self._build_prompt(page_text, story_title, style)

            logger.info("Generating illustration from story context chars=%s", len(page_text))

            # Use async client for non-blocking operation
            response = await client.aio.models.generate_content(
                model=IMAGE_MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_modalities=["IMAGE"],
                    image_config=types.ImageConfig(
                        aspect_ratio="16:9",  # Landscape for book pages
                    ),
                ),
            )

            # Extract image from response
            for part in response.parts:
                if part.inline_data:
                    # The image is returned as inline data
                    image_data = part.inline_data
                    if hasattr(image_data, "data"):
                        # Raw bytes
                        return image_data.data
                    elif hasattr(part, "as_image"):
                        # Use the as_image helper if available
                        pil_image = part.as_image()
                        # Convert PIL image to PNG bytes
                        buffer = io.BytesIO()
                        pil_image.save(buffer, format="PNG")
                        return buffer.getvalue()

            logger.warning("No image data in response")
            return None

        except Exception as e:
            log_sanitized_exception(logger, "Illustration generation failed", e)
            return None

    async def close(self):
        """Close the client and release resources."""
        if self._client is not None:
            try:
                await self._client.aio.aclose()
            except Exception:
                pass
            self._client = None


# Convenience function for one-off generation
async def generate_page_illustration(
    page_text: str,
    story_title: str,
    style: str = "children's book cartoon",
    api_key: Optional[str] = None,
) -> Optional[bytes]:
    """Generate an illustration for a story page.

    This is a convenience function that creates a generator, generates
    the illustration, and cleans up.

    Args:
        page_text: The text content of the page.
        story_title: The story title.
        style: Visual style for the illustration.
        api_key: Optional API key override.

    Returns:
        PNG image bytes if successful, None otherwise.
    """
    generator = IllustrationGenerator() if api_key is None else IllustrationGenerator(api_key=api_key)
    try:
        return await generator.generate_illustration(page_text, story_title, style)
    finally:
        await generator.close()
