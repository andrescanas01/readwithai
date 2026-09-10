"""Abstract base classes for realtime tutoring providers.

This module defines the interface that all realtime tutoring implementations
(OpenAI, Gemini ADK, etc.) must conform to, enabling clean provider switching.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, TYPE_CHECKING

from ..tutor_tools import (
    TUTOR_IDENTITY,
    TRANSFER_PRIORITY_RULES,
    PHONETIC_PRONUNCIATION_GUIDE,
)

if TYPE_CHECKING:
    from ..azure_pronunciation import WordAssessment


class RealtimeSessionState(Enum):
    """State machine for realtime tutoring session."""
    INITIALIZING = "initializing"
    CONNECTED = "connected"
    TUTORING = "tutoring"
    AWAITING_RESPONSE = "awaiting_response"
    CLOSING = "closing"
    CLOSED = "closed"
    ERROR = "error"


@dataclass
class TutoringContext:
    """Context injected into realtime tutoring session.

    This context is shared between all provider implementations and contains
    the information needed to guide the tutoring conversation.
    """
    word: str
    word_index: int
    attempts: int
    azure_insights: Optional["WordAssessment"] = None
    phoneme_history_summary: Optional[str] = None
    tools_already_tried: List[str] = field(default_factory=list)
    story_title: str = ""
    story_context: str = ""
    age_band: str = "unknown"
    word_type: str = "unclassified"

    def to_system_prompt(self) -> str:
        """Generate system prompt for realtime tutoring session.

        Uses shared prompt components from tutor_tools, adding realtime-specific
        instructions for conversation flow and session control.
        """
        weak_phonemes = ""
        if self.azure_insights and self.azure_insights.weak_phonemes:
            weak_phonemes = ", ".join(
                f"'{p.phoneme}' ({p.accuracy_score:.0f}%)"
                for p in self.azure_insights.weak_phonemes
            )

        # Context section specific to this session
        context_section = f"""
LANGUAGE: English ONLY. You speak and understand ONLY English.
- All child speech will be in English
- Transcribe and respond EXCLUSIVELY in English
- NEVER output non-English characters (no Thai, Chinese, etc.)
- If you hear unclear speech, interpret it as English phonemes

CURRENT WORD: "{self.word}"
ATTEMPTS SO FAR: {self.attempts}
{f'WEAK SOUNDS (from pronunciation analysis): {weak_phonemes}' if weak_phonemes else ''}
{f'CHRONIC PATTERNS: {self.phoneme_history_summary}' if self.phoneme_history_summary else ''}
{f'TOOLS ALREADY TRIED: {", ".join(self.tools_already_tried)}' if self.tools_already_tried else ''}

YOUR GOAL: Help the child read "{self.word}" correctly through natural conversation."""

        # Realtime-specific conversation rules
        realtime_rules = """
REALTIME CONVERSATION RULES:
1. Keep responses SHORT (1-2 sentences max) - children have short attention spans
2. Be WARM and ENCOURAGING - celebrate effort, not just success
3. TEACH PATTERNS FIRST, sounds second - every struggle is a learning opportunity
4. Use PHONETIC spellings when demonstrating sounds
5. If the child says "skip" or "help me", give them the word and end
6. NEVER make the child feel bad for struggling

VISUAL CUES - MANDATORY:
You MUST use visual tools to supplement your speech. Children learn best with BOTH audio AND visual support.
- ALWAYS start by calling cue_visual_attention(style="pulse") to draw eyes to the word
- When teaching a rule/pattern, call prompt_decoding_strategy with the rule type
- When using analogy, call teach_by_analogy with the known word and pattern
- When breaking down morphemes, call routine_morpheme_breakdown
- When targeting a specific sound, call prompt_phonetic_sound to highlight the letters
- When blending, call model_blending_assist to show segments on screen

CRITICAL - VOCALIZE CARD CONTENT:
After EVERY tool call, the tool response tells you what the child sees on the card.
You MUST vocalize that content in your next speech. The child is looking at the card
and expects to HEAR what they SEE. Follow the "you_must_vocalize" field exactly.
- For blending: say EACH segment sound slowly ("kuh" ... "ah" ... "tuh"), then blend ("cat!")
- For phonics sounds: say the sound clearly, then the full word
- For analogies: say the known word, the pattern, then the target word
- For word families: say each example word, then the target
- NEVER skip vocalizing. A silent card is useless to a child learning to read.

CONVERSATION FLOW:
1. Call cue_visual_attention(style="pulse") FIRST to focus attention
2. THINK: Does this word have a teachable pattern?
   - If YES: Use prompt_decoding_strategy, teach_by_analogy, or routine_morpheme_breakdown
   - If NO: Use prompt_phonetic_sound for specific weak sounds
3. Listen to their attempt
4. If they got it: Reinforce the PATTERN they just learned
5. If struggling: Scaffold with blending, then give word if needed"""

        # Session ending instructions (realtime-specific)
        session_ending = f"""
ENDING THE SESSION:
When you hear the child say "{self.word}" correctly (even approximately), you MUST:
1. Celebrate briefly ("Yes! Great job!")
2. Reinforce the pattern: "Now you know words with -ight!"
3. Call end_tutoring_session(success=true, reason="word_correct")

This tool call is what advances them to the next word - don't just celebrate verbally, USE THE TOOL!

If child says "skip" or "help me": call end_tutoring_session(success=false, reason="child_skip")"""

        return f"""{TUTOR_IDENTITY}
{context_section}

{TRANSFER_PRIORITY_RULES}

{realtime_rules}

{PHONETIC_PRONUNCIATION_GUIDE}
{session_ending}"""


# Type aliases for callback signatures
AudioOutputCallback = Callable[[bytes], None]
AudioDoneCallback = Callable[[], None]
TranscriptCallback = Callable[[str, bool], None]  # (text, is_final)
ToolCallCallback = Callable[[str, Dict[str, Any]], None]  # (tool_name, args)
SessionEndCallback = Callable[[bool, str, str], None]  # (success, reason, success_source)


class RealtimeTutorProvider(ABC):
    """Abstract base class for realtime tutoring providers.

    This defines the interface that both OpenAI and Gemini implementations
    must conform to. The main WebSocket handler in main.py interacts only
    with this abstraction, enabling clean provider switching via config.
    """

    @abstractmethod
    async def start_session(
        self,
        context: TutoringContext,
        on_audio_output: AudioOutputCallback,
        on_audio_done: AudioDoneCallback,
        on_transcript: TranscriptCallback,
        on_tool_call: ToolCallCallback,
        on_session_end: SessionEndCallback,
        initial_audio_bytes: Optional[bytes] = None,
    ) -> bool:
        """Start a new realtime tutoring session.

        Args:
            context: The tutoring context with word, attempts, etc.
            on_audio_output: Called with audio bytes when tutor speaks
            on_audio_done: Called when tutor finishes speaking
            on_transcript: Called with child's speech transcription
            on_tool_call: Called when tutor uses a tool (for frontend)
            on_session_end: Called when session ends (success, reason)
            initial_audio_bytes: Optional PCM16 16 kHz audio retained in the
                provider interface for compatibility. The current GA provider
                deliberately does not send it because committing pre-session
                audio created a phantom child turn; the system prompt carries
                server-owned attempt context instead.

        Returns:
            True if session started successfully, False otherwise
        """
        ...

    @abstractmethod
    async def send_audio(self, audio_bytes: bytes) -> None:
        """Send audio chunk from child to the realtime API.

        Args:
            audio_bytes: PCM16 audio at 16kHz sample rate
        """
        ...

    @abstractmethod
    async def end_session(self, reason: str = "manual") -> None:
        """End the active tutoring session.

        Args:
            reason: Why the session is ending (e.g., "manual", "timeout")
        """
        ...

    @abstractmethod
    async def interrupt_for_asr_success(self) -> None:
        """Interrupt the session because ASR detected correct word.

        This allows the local ASR to provide faster feedback than waiting
        for the realtime API's transcription.
        """
        ...

    @property
    @abstractmethod
    def is_active(self) -> bool:
        """Check if a tutoring session is currently active."""
        ...


__all__ = [
    "RealtimeSessionState",
    "TutoringContext",
    "RealtimeTutorProvider",
    "AudioOutputCallback",
    "AudioDoneCallback",
    "TranscriptCallback",
    "ToolCallCallback",
    "SessionEndCallback",
]
