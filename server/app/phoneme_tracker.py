"""Phoneme History Tracker for holistic understanding of child's pronunciation patterns.

Tracks phoneme performance across the entire reading session to identify
consistent weaknesses and patterns that inform smarter tutoring decisions.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple, TYPE_CHECKING

if TYPE_CHECKING:
    from .azure_pronunciation import WordAssessment


@dataclass
class PhonemeAttempt:
    """Single phoneme pronunciation attempt."""
    word: str
    accuracy: float
    timestamp: float


@dataclass
class PhonemeHistory:
    """Track phoneme performance across the entire reading session.

    This provides holistic understanding of which sounds the child
    struggles with consistently, not just on a single word.
    """

    # phoneme -> list of attempts
    attempts: Dict[str, List[PhonemeAttempt]] = field(default_factory=dict)

    # Track which words have been assessed
    assessed_words: List[str] = field(default_factory=list)

    def record_azure(self, word: str, assessment: "WordAssessment") -> None:
        """Record all phoneme scores from an Azure assessment.

        Args:
            word: The word that was assessed
            assessment: Azure WordAssessment with phoneme-level data
        """
        if not assessment or not assessment.phonemes:
            return

        current_time = time.time()
        self.assessed_words.append(word)

        for phoneme_result in assessment.phonemes:
            phoneme = phoneme_result.phoneme.lower()
            attempt = PhonemeAttempt(
                word=word,
                accuracy=phoneme_result.accuracy_score,
                timestamp=current_time,
            )
            self.attempts.setdefault(phoneme, []).append(attempt)

    def get_phoneme_stats(self, phoneme: str) -> Dict[str, Any]:
        """Get statistics for a specific phoneme.

        Returns:
            Dict with count, avg_accuracy, recent_trend, words
        """
        attempts = self.attempts.get(phoneme.lower(), [])
        if not attempts:
            return {"count": 0, "avg_accuracy": None, "recent_trend": None, "words": []}

        accuracies = [a.accuracy for a in attempts]
        avg = sum(accuracies) / len(accuracies)

        # Recent trend: compare last 3 vs first 3 (if enough data)
        trend = None
        if len(accuracies) >= 4:
            early_avg = sum(accuracies[:3]) / 3
            recent_avg = sum(accuracies[-3:]) / 3
            trend = recent_avg - early_avg  # Positive = improving

        return {
            "count": len(attempts),
            "avg_accuracy": avg,
            "recent_trend": trend,
            "words": [a.word for a in attempts],
        }

    def get_chronic_weak_phonemes(self, threshold: float = 60.0, min_attempts: int = 2) -> List[str]:
        """Get phonemes that are consistently weak across multiple words.

        Args:
            threshold: Accuracy below this is considered weak
            min_attempts: Minimum attempts needed to be considered chronic

        Returns:
            List of phoneme strings that are chronically weak
        """
        weak = []
        for phoneme, attempts in self.attempts.items():
            if len(attempts) < min_attempts:
                continue
            avg_accuracy = sum(a.accuracy for a in attempts) / len(attempts)
            if avg_accuracy < threshold:
                weak.append(phoneme)

        # Sort by severity (lowest accuracy first)
        weak.sort(key=lambda p: sum(a.accuracy for a in self.attempts[p]) / len(self.attempts[p]))
        return weak

    def get_improving_phonemes(self, min_improvement: float = 15.0) -> List[str]:
        """Get phonemes that show improvement over time.

        Args:
            min_improvement: Minimum accuracy improvement to count

        Returns:
            List of phoneme strings showing improvement
        """
        improving = []
        for phoneme, attempts in self.attempts.items():
            if len(attempts) < 4:
                continue
            early_avg = sum(a.accuracy for a in attempts[:3]) / 3
            recent_avg = sum(a.accuracy for a in attempts[-3:]) / 3
            if recent_avg - early_avg >= min_improvement:
                improving.append(phoneme)
        return improving

    def get_session_summary(self) -> str:
        """Generate human-readable summary for LLM context.

        Returns:
            String describing phoneme patterns in the session
        """
        if not self.attempts:
            return "No pronunciation data collected yet."

        lines = []

        # Chronic weak phonemes
        chronic_weak = self.get_chronic_weak_phonemes()
        if chronic_weak:
            weak_details = []
            for p in chronic_weak[:5]:  # Top 5
                stats = self.get_phoneme_stats(p)
                weak_details.append(f"'{p}' ({stats['avg_accuracy']:.0f}% avg across {stats['count']} attempts)")
            lines.append(f"CHRONIC WEAK SOUNDS: {', '.join(weak_details)}")

        # Improving phonemes
        improving = self.get_improving_phonemes()
        if improving:
            lines.append(f"IMPROVING SOUNDS: {', '.join(improving)}")

        # Session stats
        total_phonemes = sum(len(attempts) for attempts in self.attempts.values())
        unique_phonemes = len(self.attempts)
        lines.append(f"Session: {len(self.assessed_words)} words assessed, {total_phonemes} phoneme measurements across {unique_phonemes} unique sounds")

        return "\n".join(lines) if lines else "Limited pronunciation data available."

    def should_target_phoneme(self, phoneme: str) -> bool:
        """Check if a phoneme should be specifically targeted in tutoring.

        Returns True if:
        - Phoneme is chronically weak, OR
        - Recent accuracy is below 70%
        """
        phoneme_lower = phoneme.lower()
        if phoneme_lower not in self.attempts:
            return False

        attempts = self.attempts[phoneme_lower]
        if not attempts:
            return False

        # Check if chronically weak
        avg_accuracy = sum(a.accuracy for a in attempts) / len(attempts)
        if avg_accuracy < 60.0:
            return True

        # Check recent accuracy (last 2 attempts)
        if len(attempts) >= 2:
            recent_avg = sum(a.accuracy for a in attempts[-2:]) / 2
            if recent_avg < 70.0:
                return True

        return False

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "attempts": {
                phoneme: [
                    {"word": a.word, "accuracy": a.accuracy, "timestamp": a.timestamp}
                    for a in attempts
                ]
                for phoneme, attempts in self.attempts.items()
            },
            "assessed_words": self.assessed_words,
            "chronic_weak": self.get_chronic_weak_phonemes(),
            "summary": self.get_session_summary(),
        }


__all__ = ["PhonemeHistory", "PhonemeAttempt"]
