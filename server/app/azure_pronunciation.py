"""Azure Pronunciation Assessment service wrapper.

Provides phoneme-level pronunciation analysis for targeted tutoring feedback.
Only called during struggle (attempts >= 2) to minimize costs.
"""

from __future__ import annotations

import base64
import io
import json
import logging
import time
import wave
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import httpx

from .config import get_settings

logger = logging.getLogger(__name__)


def _pcm_to_wav(pcm_bytes: bytes, sample_rate: int = 16000, channels: int = 1, sample_width: int = 2) -> bytes:
    """Convert raw PCM bytes to WAV format with proper headers.

    Args:
        pcm_bytes: Raw PCM audio (16-bit signed little-endian)
        sample_rate: Sample rate in Hz (default: 16000)
        channels: Number of audio channels (default: 1 for mono)
        sample_width: Bytes per sample (default: 2 for 16-bit)

    Returns:
        WAV file bytes with proper RIFF headers
    """
    wav_buffer = io.BytesIO()
    with wave.open(wav_buffer, 'wb') as wav_file:
        wav_file.setnchannels(channels)
        wav_file.setsampwidth(sample_width)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(pcm_bytes)
    return wav_buffer.getvalue()


@dataclass
class PhonemeResult:
    """Single phoneme assessment result."""

    phoneme: str  # IPA symbol (e.g., "th", "r") or SAPI format
    accuracy_score: float  # 0-100

    @property
    def is_weak(self) -> bool:
        """Phoneme needs practice if below 70%."""
        return self.accuracy_score < 70.0


@dataclass
class WordAssessment:
    """Full pronunciation assessment for a word."""

    word: str
    accuracy_score: float  # Overall word accuracy 0-100
    fluency_score: float  # How smooth/natural 0-100
    completeness_score: float  # All sounds present 0-100
    phonemes: List[PhonemeResult] = field(default_factory=list)
    error_type: Optional[str] = None  # "Mispronunciation", "Omission", etc.

    @property
    def weakest_phoneme(self) -> Optional[PhonemeResult]:
        """Return the phoneme with lowest accuracy."""
        if not self.phonemes:
            return None
        return min(self.phonemes, key=lambda p: p.accuracy_score)

    @property
    def weak_phonemes(self) -> List[PhonemeResult]:
        """Return all phonemes below 70% accuracy."""
        return [p for p in self.phonemes if p.is_weak]

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dict for logging/serialization."""
        return {
            "word": self.word,
            "accuracy_score": self.accuracy_score,
            "fluency_score": self.fluency_score,
            "completeness_score": self.completeness_score,
            "phonemes": [
                {"phoneme": p.phoneme, "accuracy": p.accuracy_score}
                for p in self.phonemes
            ],
            "error_type": self.error_type,
            "weakest_phoneme": self.weakest_phoneme.phoneme
            if self.weakest_phoneme
            else None,
        }


class AzurePronunciationService:
    """Async wrapper for Azure Pronunciation Assessment API.

    Usage:
        service = AzurePronunciationService(subscription_key, region)
        result = await service.assess(audio_bytes, reference_text="through")
        if result and result.weakest_phoneme:
            print(f"Focus on: {result.weakest_phoneme.phoneme}")
    """

    def __init__(
        self,
        subscription_key: str,
        region: str = "eastus",
        language: str = "en-US",
        timeout: float = 10.0,
    ):
        self._subscription_key = subscription_key
        self._region = region
        self._language = language
        self._timeout = timeout
        self._endpoint = f"https://{region}.stt.speech.microsoft.com/speech/recognition/conversation/cognitiveservices/v1"
        self._disabled_reason: Optional[str] = None
        logger.info(
            f"AzurePronunciationService initialized (region: {region}, language: {language})"
        )

    async def assess(
        self,
        audio_bytes: bytes,
        reference_text: str,
        *,
        granularity: str = "Phoneme",  # "Word" | "Phoneme" | "FullText"
    ) -> Optional[WordAssessment]:
        """
        Assess pronunciation of audio against reference text.

        Args:
            audio_bytes: Raw PCM audio (16kHz, 16-bit, mono)
            reference_text: The expected word/phrase
            granularity: Level of detail ("Phoneme" recommended)

        Returns:
            WordAssessment with phoneme-level scores, or None on failure.
        """
        if not audio_bytes or not reference_text:
            logger.warning("Azure assess called with empty audio or reference text")
            return None

        if self._disabled_reason:
            logger.debug("Azure assessment skipped: %s", self._disabled_reason)
            return None

        # Convert raw PCM to WAV format with proper headers
        wav_bytes = _pcm_to_wav(audio_bytes, sample_rate=16000, channels=1, sample_width=2)
        logger.info(f"Azure: converted {len(audio_bytes)} PCM bytes to {len(wav_bytes)} WAV bytes")

        # Build pronunciation assessment config as JSON
        pronunciation_config = {
            "referenceText": reference_text,
            "gradingSystem": "HundredMark",
            "granularity": granularity,
            "enableMiscue": True,  # Detect insertions/omissions
            "phonemeAlphabet": "IPA",  # Use IPA for phoneme symbols
        }

        # Base64-encode the JSON config for the header
        config_json = json.dumps(pronunciation_config)
        config_b64 = base64.b64encode(config_json.encode("utf-8")).decode("utf-8")

        headers = {
            "Ocp-Apim-Subscription-Key": self._subscription_key,
            "Content-Type": "audio/wav",
            "Accept": "application/json",
            "Pronunciation-Assessment": config_b64,
        }

        params = {
            "language": self._language,
            "format": "detailed",
        }

        start_time = time.time()
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                response = await client.post(
                    self._endpoint,
                    headers=headers,
                    params=params,
                    content=wav_bytes,
                )
                response.raise_for_status()
                data = response.json()

            elapsed_ms = (time.time() - start_time) * 1000
            logger.info(
                "Azure Pronunciation Assessment completed in %.0fms reference_chars=%s",
                elapsed_ms,
                len(reference_text),
            )

            return self._parse_response(data, reference_text)

        except httpx.TimeoutException:
            elapsed_ms = (time.time() - start_time) * 1000
            logger.warning(
                f"Azure Pronunciation Assessment timed out after {elapsed_ms:.0f}ms"
            )
            return None
        except httpx.HTTPStatusError as e:
            logger.error(
                "Azure API error status=%s",
                e.response.status_code,
            )
            if e.response.status_code in (401, 403):
                self._disabled_reason = f"auth_error_{e.response.status_code}"
                logger.error(
                    "Azure Pronunciation Assessment disabled for this process after HTTP %s. "
                    "Check AZURE_PRONUNCIATION_ENABLED, AZURE_SPEECH_KEY, and AZURE_SPEECH_REGION.",
                    e.response.status_code,
                )
            return None
        except Exception as e:
            logger.error("Azure assessment failed category=%s", type(e).__name__)
            return None

    def _parse_response(
        self, data: Dict[str, Any], reference_text: str
    ) -> Optional[WordAssessment]:
        """Parse Azure API response into WordAssessment."""
        try:
            recognition_status = data.get("RecognitionStatus")
            if recognition_status != "Success":
                logger.warning(f"Azure recognition status: {recognition_status}")
                return None

            nbest = data.get("NBest", [])
            if not nbest:
                logger.warning("Azure response has no NBest results")
                return None

            best = nbest[0]
            pa = best.get("PronunciationAssessment", {})
            words = best.get("Words", [])

            # Find the word matching reference_text
            target_word = None
            for w in words:
                if w.get("Word", "").lower() == reference_text.lower():
                    target_word = w
                    break

            if not target_word:
                # Fallback: use first word
                target_word = words[0] if words else {}

            word_pa = target_word.get("PronunciationAssessment", {})
            phonemes_raw = target_word.get("Phonemes", [])

            phonemes = [
                PhonemeResult(
                    phoneme=p.get("Phoneme", "?"),
                    accuracy_score=p.get("PronunciationAssessment", {}).get(
                        "AccuracyScore", 0.0
                    ),
                )
                for p in phonemes_raw
            ]

            result = WordAssessment(
                word=target_word.get("Word", reference_text),
                accuracy_score=word_pa.get(
                    "AccuracyScore", pa.get("AccuracyScore", 0.0)
                ),
                fluency_score=pa.get("FluencyScore", 0.0),
                completeness_score=pa.get("CompletenessScore", 0.0),
                phonemes=phonemes,
                error_type=word_pa.get("ErrorType"),
            )

            # Log the assessment result
            logger.info(
                "Azure assessment accuracy=%.0f%% fluency=%.0f%% phoneme_count=%s "
                "weakest_accuracy=%s",
                result.accuracy_score,
                result.fluency_score,
                len(phonemes),
                (
                    f"{result.weakest_phoneme.accuracy_score:.0f}%"
                    if result.weakest_phoneme
                    else "N/A"
                ),
            )

            return result

        except Exception as e:
            logger.error("Failed to parse Azure response category=%s", type(e).__name__)
            return None


# Singleton instance (lazy initialization)
_service_instance: Optional[AzurePronunciationService] = None


def get_azure_service() -> Optional[AzurePronunciationService]:
    """Get or create the Azure service singleton.

    Returns None if Azure credentials are not configured or disabled.
    """
    global _service_instance

    settings = get_settings()

    # Check if Azure is enabled
    if not settings.azure_enabled:
        return None

    if _service_instance is not None:
        return _service_instance

    _service_instance = AzurePronunciationService(
        subscription_key=settings.azure_speech_key,
        region=settings.azure_speech_region,
        timeout=settings.azure_timeout_seconds,
    )
    return _service_instance


__all__ = [
    "AzurePronunciationService",
    "WordAssessment",
    "PhonemeResult",
    "get_azure_service",
]
