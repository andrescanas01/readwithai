"""OCR helpers for parsing word lists from teacher sheet images.

Uses Gemini 2.5 Flash multimodal generation to extract individual words from
a photo. The endpoint that calls this returns the parsed list to the frontend
for user review before any database write.
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import List, Optional

logger = logging.getLogger(__name__)

OCR_MODEL = "gemini-2.5-flash"

OCR_PROMPT = """You are extracting a vocabulary word list from an image (a worksheet, flashcard set, or handwritten word sheet).

Return ONLY a JSON object of the form: {"words": ["word1", "word2", ...]}

Rules:
- Each entry must be a single word visible on the page.
- Lowercase every word.
- Do not include numbers, page headers, names, dates, decorations, or stickers.
- Do not invent words that are not visible.
- Preserve apostrophes in contractions (e.g. "don't") and hyphens in compound words (e.g. "ice-cream").
- If the image contains no words, return {"words": []}.
- Output JSON only. No prose, no markdown fences."""


class OCRConfigurationError(RuntimeError):
    """Raised when OCR cannot run because configuration is missing."""


class OCRError(RuntimeError):
    """Raised when OCR fails (network error, malformed response, etc.)."""


def _parse_json_response(text: str) -> List[str]:
    """Parse the text body returned by Gemini into a list of words.

    Defensive against:
    - Triple-backtick fences (```json ... ``` or ``` ... ```)
    - Leading/trailing whitespace
    - Missing/extra fields

    Returns an empty list if the body does not contain a valid {"words": [...]}.
    """
    if not text:
        return []

    cleaned = text.strip()
    fence_match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", cleaned, flags=re.DOTALL)
    if fence_match:
        cleaned = fence_match.group(1).strip()

    try:
        payload = json.loads(cleaned)
    except json.JSONDecodeError:
        logger.warning("OCR response was not valid JSON; returning empty list")
        return []

    if not isinstance(payload, dict):
        return []

    words = payload.get("words", [])
    if not isinstance(words, list):
        return []

    return [w for w in words if isinstance(w, str)]


async def parse_words_from_image(
    image_bytes: bytes,
    mime_type: str,
    api_key: Optional[str] = None,
) -> List[str]:
    """Send an image to Gemini and return the raw extracted word list.

    The caller is responsible for further normalization (lowercasing, dedup,
    punctuation stripping) via ``word_bank.normalize_word_list``.

    Args:
        image_bytes: Raw image bytes.
        mime_type: MIME type (e.g. ``image/jpeg``).
        api_key: Optional API key override; otherwise read from ``GEMINI_API_KEY``.

    Raises:
        OCRConfigurationError: If no API key is available.
        OCRError: If the Gemini call or response parsing fails.
    """
    key = api_key or os.getenv("GEMINI_API_KEY")
    if not key:
        raise OCRConfigurationError("GEMINI_API_KEY is not set")

    try:
        from google import genai
        from google.genai import types
    except ImportError as exc:
        raise OCRError("google-genai package is not installed") from exc

    client = genai.Client(
        api_key=key,
        http_options=types.HttpOptions(api_version="v1beta"),
    )

    try:
        response = await client.aio.models.generate_content(
            model=OCR_MODEL,
            contents=[
                types.Part.from_bytes(data=image_bytes, mime_type=mime_type),
                OCR_PROMPT,
            ],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
            ),
        )
    except Exception as exc:
        logger.warning("Gemini OCR call failed category=%s", type(exc).__name__)
        raise OCRError("Gemini OCR call failed") from exc

    text = getattr(response, "text", None) or ""
    return _parse_json_response(text)
