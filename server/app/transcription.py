"""Utilities for processing transcription results."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Dict, Optional

logger = logging.getLogger(__name__)


@dataclass
class WordResult:
    word: str
    correct: bool
    similarity: float
    expected: str
    error_type: Optional[str] = None  # "Visual", "Phonological", "Semantic", "None"


@dataclass
class SessionState:
    story_id: str
    words: list[str]
    current_index: int = 0
    # Map word index to number of attempts
    word_attempts: Dict[int, int] = field(default_factory=dict)
    last_activity_time: float = field(default_factory=time.time)
    # ASR debouncing: track last incorrect attempt to avoid counting rapid duplicates
    _last_incorrect_word: Optional[str] = None
    _last_incorrect_time: float = 0.0
    _last_incorrect_word_index: int = -1
    # Debounce window in seconds - same word within this window won't increment attempts
    DEBOUNCE_WINDOW: float = field(default=1.5, repr=False)
    # Extended debounce during active tutoring (sounding out)
    # Children making phonetic attempts like "kuh... kuh-at... cat" should count as one process
    ACTIVE_DEBOUNCE_WINDOW: float = field(default=3.0, repr=False)

    def expected_word(self) -> str:
        return self.words[self.current_index] if self.current_index < len(self.words) else ""

    def _is_debounced_duplicate(self, transcript_word: str, in_active_episode: bool = False) -> bool:
        """Check if this is a duplicate of a recent incorrect attempt (ASR debouncing).

        Args:
            transcript_word: The word transcribed by ASR
            in_active_episode: Whether child is currently in active tutoring episode
                              (uses longer debounce window when sounding out)
        """
        now = time.time()
        normalized_word = transcript_word.lower().strip()

        # Use longer window during active tutoring episodes
        # Children sounding out words naturally produce multiple phonetic attempts quickly
        # "kuh... kuh-at... cat" should count as one sounding-out process, not 2-3 failed attempts
        window = self.ACTIVE_DEBOUNCE_WINDOW if in_active_episode else self.DEBOUNCE_WINDOW

        last_norm = self._last_incorrect_word.lower().strip() if self._last_incorrect_word else ""
        same_or_similar = False
        if last_norm:
            if last_norm == normalized_word:
                same_or_similar = True
            else:
                similarity = SequenceMatcher(None, last_norm, normalized_word).ratio()
                shared_prefix = (
                    len(last_norm) >= 2
                    and len(normalized_word) >= 2
                    and last_norm[:2] == normalized_word[:2]
                )
                same_or_similar = similarity >= 0.72 or shared_prefix

        # Check if same/similar word, same word_index, within debounce window
        is_duplicate = (
            self._last_incorrect_word is not None
            and same_or_similar
            and self._last_incorrect_word_index == self.current_index
            and (now - self._last_incorrect_time) < window
        )

        return is_duplicate

    def _record_incorrect_attempt(self, transcript_word: str) -> None:
        """Record this incorrect attempt for debouncing purposes."""
        self._last_incorrect_word = transcript_word
        self._last_incorrect_time = time.time()
        self._last_incorrect_word_index = self.current_index

    def register_attempt(self, transcript_word: str, in_active_episode: bool = False) -> WordResult:
        """Register a reading attempt and determine if it's correct.

        Args:
            transcript_word: The word transcribed by ASR
            in_active_episode: Whether child is currently in active tutoring episode
                              (uses longer debounce window when sounding out)
        """
        self.last_activity_time = time.time()
        expected = self.expected_word()
        if not expected:
            return WordResult(word=transcript_word, correct=False, similarity=0.0, expected="", error_type="None")

        expected_stripped = "".join(c for c in expected.lower() if c.isalnum() or c == "'")
        transcript_stripped = "".join(c for c in transcript_word.lower() if c.isalnum() or c == "'")
        similarity = SequenceMatcher(None, expected_stripped, transcript_stripped).ratio()
        correct = similarity >= 0.85

        # Increment attempts for the current word index (with debouncing)
        if not correct:
            # Check if this is a debounced duplicate (use longer window during tutoring)
            if self._is_debounced_duplicate(transcript_word, in_active_episode):
                logger.debug(
                    "ATTEMPT: debounced word_index=%s in_episode=%s",
                    self.current_index,
                    in_active_episode,
                )
            else:
                old_count = self.word_attempts.get(self.current_index, 0)
                self.word_attempts[self.current_index] = old_count + 1
                logger.info(
                    "ATTEMPT TRACKING: word_index=%s attempts=%s->%s similarity=%.2f",
                    self.current_index,
                    old_count,
                    self.word_attempts[self.current_index],
                    similarity,
                )

            # Always record for debouncing (even if debounced, to extend the window)
            self._record_incorrect_attempt(transcript_word)

        error_type = "None"
        if not correct:
            # Basic heuristic for error type (can be refined later)
            if similarity > 0.6:
                error_type = "Phonological"
            elif similarity > 0.3:
                error_type = "Visual"
            else:
                error_type = "Semantic" # or unknown

        if correct and self.current_index < len(self.words):
            old_index = self.current_index
            self.current_index += 1
            # Clear debounce state when moving to a new word
            self._last_incorrect_word = None
            self._last_incorrect_time = 0.0
            self._last_incorrect_word_index = -1
            logger.info(f"ATTEMPT TRACKING: word_index advanced from {old_index} to {self.current_index}, "
                       f"word_attempts state: {dict(self.word_attempts)}")

        return WordResult(
            word=transcript_word,
            correct=correct,
            similarity=similarity,
            expected=expected,
            error_type=error_type
        )

    def register_correct_match(self, transcript_word: str, similarity: float) -> WordResult:
        """Advance after the scorer accepted a match, preserving the ASR token."""
        self.last_activity_time = time.time()
        expected = self.expected_word()
        if not expected:
            return WordResult(word=transcript_word, correct=False, similarity=0.0, expected="", error_type="None")

        if self.current_index < len(self.words):
            old_index = self.current_index
            self.current_index += 1
            self._last_incorrect_word = None
            self._last_incorrect_time = 0.0
            self._last_incorrect_word_index = -1
            logger.info(
                "ATTEMPT TRACKING: word_index advanced from %s to %s, word_attempts state: %s",
                old_index,
                self.current_index,
                dict(self.word_attempts),
            )

        return WordResult(
            word=transcript_word,
            correct=True,
            similarity=similarity,
            expected=expected,
            error_type="None",
        )
    
    def get_attempts_for_current(self) -> int:
        attempts = self.word_attempts.get(self.current_index, 0)
        logger.debug(f"ATTEMPT: get_attempts word_index={self.current_index}, attempts={attempts}")
        return attempts

    def advance_manually(self) -> bool:
        """Move past one word without recording an ASR attempt or success."""
        if self.complete:
            return False
        self.current_index += 1
        self.last_activity_time = time.time()
        self._last_incorrect_word = None
        self._last_incorrect_time = 0.0
        self._last_incorrect_word_index = -1
        return True

    @property
    def complete(self) -> bool:
        return self.current_index >= len(self.words)


__all__ = [
    "SessionState",
    "WordResult",
]
