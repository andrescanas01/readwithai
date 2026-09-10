"""Rule-based tutor controller (Phase A + Phase B Episode System + Response Windows).

Phase A goal:
- Preserve pedagogical context across a reading session.
- Make sequential, teacher-like escalation deterministic ("ladder"), while still
  using the LLM to fill in the *content* (tool arguments, wording).

Phase B goal:
- Multi-step tutoring episodes with explicit progression
- Azure-informed phoneme targeting
- Structured expected responses for child utterance matching

Response Windows:
- After tutor speaks, track "response window" where child's speech is evaluated
  as a RESPONSE to the prompt, not a new word attempt
- Prevents attempt inflation during teaching moments
- Enables conversational tutoring flow
"""

from __future__ import annotations

import logging
import uuid
from collections import deque
from dataclasses import dataclass, field
from time import time
from typing import Any, Deque, Dict, List, Optional, Set, Tuple, TYPE_CHECKING
from difflib import SequenceMatcher

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

from .logging_utils import log_sanitized_exception
from .tutor_decision import TutorToolName
from .tutor_policy import (
    REGULAR_TUTOR_POLICY_CANDIDATE_V1,
    TutorAnswerState,
    TutorDecisionContext,
    TutorResponsePurpose,
    maximum_audible_words,
)
from .tutor_tools import TRANSFER_TOOL_NAMES

if TYPE_CHECKING:
    from .azure_pronunciation import WordAssessment

logger = logging.getLogger(__name__)


# =============================================================================
# Response Window System
# =============================================================================


@dataclass
class ResponseWindow:
    """Tracks the active response window after a tutor action.

    After the tutor speaks, we enter a "response window" where the child's speech
    is evaluated as a RESPONSE to the prompt, not a new word attempt. This prevents
    counting "kuh" as a failed attempt when the tutor just asked them to say "kuh".
    """

    # When the window was opened (for timeout calculation)
    opened_at: float = field(default_factory=time)

    # When audio playback ended (window truly "active" from this point)
    playback_ended_at: Optional[float] = None

    # The tutor action that opened this window
    tool_name: str = ""
    word_index: int = -1
    expected_word: str = ""

    # What responses are acceptable
    expected_response_type: str = ""  # "sound_repeat" | "segment_blend" | "word_repeat"
    expected_targets: List[str] = field(default_factory=list)  # Acceptable strings

    # Window configuration
    duration_seconds: float = 8.0  # Time to wait for response after playback ends

    # State tracking
    is_active: bool = False
    matched_response: Optional[str] = None

    def activate(self) -> None:
        """Called when tutor audio playback ends - window is now truly active."""
        self.playback_ended_at = time()
        self.is_active = True
        logger.info(
            "RESPONSE_WINDOW: Activated tool=%s word_index=%s response_type=%s target_count=%s",
            self.tool_name,
            self.word_index,
            self.expected_response_type,
            len(self.expected_targets),
        )

    def is_expired(self) -> bool:
        """Check if window has timed out."""
        if not self.playback_ended_at:
            return False
        return (time() - self.playback_ended_at) > self.duration_seconds

    def matches(self, spoken: str) -> Tuple[bool, str]:
        """Check if spoken utterance matches expected response.

        Returns (matched: bool, match_type: str)
        match_type can be: "exact", "fuzzy", "partial", "none"
        """
        spoken_norm = _norm(spoken)
        if not spoken_norm:
            return False, "none"

        # Check each target
        for target in self.expected_targets:
            target_norm = _norm(target)
            if not target_norm:
                continue

            # Exact match
            if spoken_norm == target_norm:
                logger.info("RESPONSE_WINDOW: Exact match")
                return True, "exact"

            # Fuzzy match for sounds (75% threshold - more lenient for children)
            if self.expected_response_type == "sound_repeat":
                # Short sounds need looser matching
                if len(spoken_norm) <= len(target_norm) + 2:
                    ratio = SequenceMatcher(None, spoken_norm, target_norm).ratio()
                    if ratio >= 0.70:
                        logger.info("RESPONSE_WINDOW: Fuzzy sound match ratio=%.2f", ratio)
                        return True, "fuzzy"
                # Also accept if they said something starting with target
                if spoken_norm.startswith(target_norm[:2]) and len(spoken_norm) <= 4:
                    logger.info("RESPONSE_WINDOW: Prefix match")
                    return True, "partial"

            # Fuzzy match for word repeats (85% threshold)
            elif self.expected_response_type == "word_repeat":
                ratio = SequenceMatcher(None, spoken_norm, target_norm).ratio()
                if ratio >= 0.85:
                    logger.info("RESPONSE_WINDOW: Fuzzy word match ratio=%.2f", ratio)
                    return True, "fuzzy"

            # Segment blend: check if spoken matches any segment
            elif self.expected_response_type == "segment_blend":
                ratio = SequenceMatcher(None, spoken_norm, target_norm).ratio()
                if ratio >= 0.70:
                    logger.info("RESPONSE_WINDOW: Segment match ratio=%.2f", ratio)
                    return True, "fuzzy"

        return False, "none"


def create_response_window_for_tool(
    tool_name: str,
    word_index: int,
    expected_word: str,
    payload: Dict[str, Any],
) -> Optional[ResponseWindow]:
    """Create appropriate ResponseWindow based on tutor tool.

    Returns None for tools that don't expect a response (e.g., visual cues only).

    Args:
        tool_name: The tutor tool that was invoked
        word_index: Index of the current word
        expected_word: The word the child is trying to read
        payload: The tool's payload containing args like grapheme, segments, etc.
    """
    # Import here to avoid circular imports
    try:
        from .tutor import PHONEME_TTS_MAP
    except ImportError:
        PHONEME_TTS_MAP = {}

    if tool_name == "prompt_phonetic_sound":
        grapheme = payload.get("grapheme", "")
        sound_label = payload.get("sound_label", "")
        say_this = payload.get("say_this", "")

        # Build acceptable targets
        targets = []
        if grapheme:
            targets.append(grapheme)
        if sound_label:
            targets.append(sound_label)
        if say_this:
            targets.append(say_this)
        # Add TTS representation (e.g., "kuh" for "k")
        if grapheme and grapheme.lower() in PHONEME_TTS_MAP:
            targets.append(PHONEME_TTS_MAP[grapheme.lower()])

        if not targets:
            return None

        return ResponseWindow(
            tool_name=tool_name,
            word_index=word_index,
            expected_word=expected_word,
            expected_response_type="sound_repeat",
            expected_targets=targets,
            duration_seconds=8.0,
        )

    elif tool_name == "model_blending_assist":
        segments = payload.get("segments", [])
        if not segments:
            segments = []

        # Accept any segment OR the whole word
        targets = list(segments) + [expected_word]

        return ResponseWindow(
            tool_name=tool_name,
            word_index=word_index,
            expected_word=expected_word,
            expected_response_type="segment_blend",
            expected_targets=targets,
            duration_seconds=10.0,  # Longer for blending
        )

    elif tool_name == "supply_word_model":
        return ResponseWindow(
            tool_name=tool_name,
            word_index=word_index,
            expected_word=expected_word,
            expected_response_type="word_repeat",
            expected_targets=[expected_word],
            duration_seconds=6.0,
        )

    elif tool_name == "play_word_audio_slow":
        return ResponseWindow(
            tool_name=tool_name,
            word_index=word_index,
            expected_word=expected_word,
            expected_response_type="word_repeat",
            expected_targets=[expected_word],
            duration_seconds=8.0,
        )

    elif tool_name == "prompt_decoding_strategy":
        # After teaching a decoding strategy, expect the word
        return ResponseWindow(
            tool_name=tool_name,
            word_index=word_index,
            expected_word=expected_word,
            expected_response_type="word_repeat",
            expected_targets=[expected_word],
            duration_seconds=10.0,
        )

    elif tool_name == "teach_by_analogy":
        # After teaching by analogy, expect the target word
        target = payload.get("target_word", expected_word)
        known = payload.get("known_word", "")
        return ResponseWindow(
            tool_name=tool_name,
            word_index=word_index,
            expected_word=expected_word,
            expected_response_type="word_repeat",
            expected_targets=[target, known] if known else [target],
            duration_seconds=10.0,
        )

    elif tool_name == "teach_word_family":
        # After teaching word family, expect the target word
        target = payload.get("target_word", expected_word)
        return ResponseWindow(
            tool_name=tool_name,
            word_index=word_index,
            expected_word=expected_word,
            expected_response_type="word_repeat",
            expected_targets=[target],
            duration_seconds=10.0,
        )

    elif tool_name == "routine_morpheme_breakdown":
        # After morpheme breakdown, expect the whole word
        return ResponseWindow(
            tool_name=tool_name,
            word_index=word_index,
            expected_word=expected_word,
            expected_response_type="word_repeat",
            expected_targets=[expected_word],
            duration_seconds=12.0,  # Longer for complex words
        )

    # Visual-only tools and normalize_struggle don't expect a response
    # cue_visual_attention, normalize_struggle, contrast_minimal_pairs
    return None


# =============================================================================
# Phase B: Episode System
# =============================================================================


@dataclass
class ExpectedResponse:
    """What we expect the child to say next in a tutoring episode step."""

    kind: str  # "repeat_sound" | "blend_segments" | "whole_word" | "any"
    target: Optional[str] = None  # Single target (e.g., "th", "curious")
    targets: Optional[List[str]] = None  # Multiple targets (e.g., ["cu", "ri", "ous"])

    def matches(self, spoken: str) -> bool:
        """Check if the spoken utterance matches the expected response.

        Uses fuzzy matching to handle ASR quirks.
        """
        if not spoken:
            return False

        spoken_norm = _norm(spoken)
        if not spoken_norm:
            return False

        if self.kind == "any":
            return True

        if self.kind == "whole_word":
            if not self.target:
                return False
            target_norm = _norm(self.target)
            # Exact match or high similarity
            if spoken_norm == target_norm:
                return True
            return SequenceMatcher(None, spoken_norm, target_norm).ratio() >= 0.85

        if self.kind == "repeat_sound":
            if not self.target:
                return False
            target_norm = _norm(self.target)
            # For sounds, accept if spoken matches or starts with target
            if spoken_norm == target_norm:
                return True
            if len(spoken_norm) <= len(target_norm) + 2 and spoken_norm.startswith(target_norm[:2]):
                return True
            return SequenceMatcher(None, spoken_norm, target_norm).ratio() >= 0.80

        if self.kind == "blend_segments":
            # For blending, check if spoken resembles any of the target segments
            if self.targets:
                for t in self.targets:
                    t_norm = _norm(t)
                    if spoken_norm == t_norm or SequenceMatcher(None, spoken_norm, t_norm).ratio() >= 0.75:
                        return True
            return False

        return False


@dataclass
class EpisodeStep:
    """Single step in a tutoring episode."""

    step_index: int
    step_type: str  # "phonics" | "blend_segment" | "blend_word" | "model" | "praise"
    tool_name: str
    expected_response: ExpectedResponse
    azure_phoneme_target: Optional[str] = None
    azure_accuracy_before: Optional[float] = None
    completed_at: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert to wire protocol format."""
        return {
            "step_index": self.step_index,
            "step_type": self.step_type,
            "tool_name": self.tool_name,
            "expected_response": {
                "kind": self.expected_response.kind,
                "target": self.expected_response.target,
                "targets": self.expected_response.targets,
            },
            "azure_phoneme_target": self.azure_phoneme_target,
            "completed": self.completed_at is not None,
        }


@dataclass
class TutoringEpisode:
    """Multi-step tutoring episode for a single word."""

    episode_id: str
    word_index: int
    expected_word: str
    steps: List[EpisodeStep] = field(default_factory=list)
    current_step_index: int = 0
    azure_initial: Optional["WordAssessment"] = None
    azure_final: Optional["WordAssessment"] = None
    started_at: float = field(default_factory=time)
    max_duration_seconds: float = 45.0  # Time budget per episode

    @property
    def current_step(self) -> Optional[EpisodeStep]:
        """Get the current step, or None if all steps completed."""
        if 0 <= self.current_step_index < len(self.steps):
            return self.steps[self.current_step_index]
        return None

    @property
    def is_timed_out(self) -> bool:
        """Check if episode has exceeded its time budget."""
        return (time() - self.started_at) > self.max_duration_seconds

    @property
    def is_complete(self) -> bool:
        """Check if all steps have been completed."""
        return self.current_step_index >= len(self.steps)

    def advance_step(self) -> Optional[EpisodeStep]:
        """Mark current step complete and move to next.

        Returns the new current step, or None if episode is complete.
        """
        if self.current_step:
            self.current_step.completed_at = time()
        self.current_step_index += 1
        logger.info(f"EPISODE {self.episode_id}: advanced to step {self.current_step_index}")
        return self.current_step

    def to_protocol_dict(self) -> Dict[str, Any]:
        """Convert to wire protocol format for frontend."""
        current = self.current_step
        return {
            "episode_id": self.episode_id,
            "word_index": self.word_index,
            "expected_word": self.expected_word,
            "step_index": self.current_step_index,
            "step_type": current.step_type if current else None,
            "tool_name": current.tool_name if current else None,
            "expected_response": {
                "kind": current.expected_response.kind,
                "target": current.expected_response.target,
                "targets": current.expected_response.targets,
            } if current else None,
            "azure_insights": {
                "phoneme_target": current.azure_phoneme_target,
                "accuracy": current.azure_accuracy_before,
            } if current and current.azure_phoneme_target else None,
            "started_at": self.started_at,
            "elapsed_seconds": time() - self.started_at,
        }


def create_phonics_episode(
    word_index: int,
    expected_word: str,
    azure_insights: Optional["WordAssessment"] = None,
) -> TutoringEpisode:
    """Create a multi-step phonics episode for a word.

    The episode follows the Science of Reading approach:
    1. prompt_phonetic_sound - Target weakest phoneme (from Azure if available)
    2. model_blending_assist - Blend all segments together
    3. Confirm whole word

    Args:
        word_index: Index of the word in the story
        expected_word: The word the child is trying to read
        azure_insights: Optional pronunciation assessment for phoneme targeting

    Returns:
        A TutoringEpisode with pre-defined steps
    """
    episode_id = f"ep_{word_index}_{uuid.uuid4().hex[:8]}"

    # Determine phoneme target from Azure
    phoneme_target = None
    phoneme_accuracy = None
    if azure_insights and azure_insights.weakest_phoneme:
        phoneme_target = azure_insights.weakest_phoneme.phoneme
        phoneme_accuracy = azure_insights.weakest_phoneme.accuracy_score

    # Fallback: use first 2 characters as target sound
    sound_target = phoneme_target or expected_word[:2].lower()

    # Build episode steps
    steps = [
        EpisodeStep(
            step_index=0,
            step_type="phonics",
            tool_name="prompt_phonetic_sound",
            expected_response=ExpectedResponse(
                kind="repeat_sound",
                target=sound_target,
            ),
            azure_phoneme_target=phoneme_target,
            azure_accuracy_before=phoneme_accuracy,
        ),
        EpisodeStep(
            step_index=1,
            step_type="blend_word",
            tool_name="model_blending_assist",
            expected_response=ExpectedResponse(
                kind="blend_segments",
                # Targets will be filled by LLM when it generates segments
                targets=None,
            ),
        ),
        EpisodeStep(
            step_index=2,
            step_type="confirm",
            tool_name="confirm_whole_word",
            expected_response=ExpectedResponse(
                kind="whole_word",
                target=expected_word,
            ),
        ),
    ]

    episode = TutoringEpisode(
        episode_id=episode_id,
        word_index=word_index,
        expected_word=expected_word,
        steps=steps,
        azure_initial=azure_insights,
    )

    logger.info(
        "EPISODE CREATED: %s word_index=%s phoneme_target_present=%s steps=%s",
        episode_id,
        word_index,
        phoneme_target is not None,
        len(steps),
    )

    return episode


def should_exit_episode(
    episode: TutoringEpisode,
    word_correct: bool = False,
    azure_current: Optional["WordAssessment"] = None,
) -> Tuple[bool, str]:
    """Determine if a tutoring episode should exit.

    Exit conditions (in priority order):
    1. Child read the word correctly
    2. Episode timed out
    3. All steps completed
    4. Azure shows significant improvement (accuracy >= 80%)
    5. Azure shows big improvement (+30% from initial)

    Args:
        episode: The current tutoring episode
        word_correct: Whether the child just read the word correctly
        azure_current: Current pronunciation assessment (optional)

    Returns:
        Tuple of (should_exit: bool, reason: str)
    """
    # Priority 1: Word read correctly
    if word_correct:
        return True, "word_correct"

    # Priority 2: Time budget exceeded
    if episode.is_timed_out:
        elapsed = time() - episode.started_at
        logger.warning(f"EPISODE {episode.episode_id}: timed out after {elapsed:.1f}s")
        return True, "timeout"

    # Priority 3: All steps completed
    if episode.is_complete:
        return True, "steps_completed"

    # Priority 4 & 5: Azure-based exit criteria
    if azure_current and episode.azure_initial:
        initial_acc = episode.azure_initial.accuracy_score
        current_acc = azure_current.accuracy_score

        # Success: accuracy improved to >= 80%
        if current_acc >= 80.0:
            logger.info(f"EPISODE {episode.episode_id}: Azure success - accuracy {current_acc:.0f}%")
            return True, f"azure_success_{current_acc:.0f}%"

        # Big improvement: +30% or more
        improvement = current_acc - initial_acc
        if improvement >= 30.0:
            logger.info(f"EPISODE {episode.episode_id}: Azure improvement +{improvement:.0f}%")
            return True, f"azure_improvement_+{improvement:.0f}%"

    return False, ""


# =============================================================================
# Phase A: Intervention Ladder (enhanced with transfer priority)
# =============================================================================


# Updated ladder prioritizes transferable learning over sounding out
# Based on Castles et al. (2018) "Ending the Reading Wars"
LADDER: List[str] = [
    "cue_visual_attention",        # Non-invasive attention cue
    "prompt_decoding_strategy",    # Teach transferable phonics rule FIRST
    "teach_by_analogy",            # Use known words to decode unknown
    "teach_word_family",           # Show word belongs to a pattern family
    "prompt_phonetic_sound",       # Target specific weak sound
    "routine_morpheme_breakdown",  # For words with prefixes/suffixes
    "model_blending_assist",       # Sound out segments
    "supply_word_model",           # Last resort
]


# TRANSFER_TOOL_NAMES imported from tutor_tools for smart selection


@dataclass(frozen=True)
class InterventionDecision:
    tool_name: str
    reason: str
    # If present, execute tool immediately without asking the LLM for arguments.
    args: Optional[Dict[str, Any]] = None
    # Azure-derived phoneme target (for targeted phonics interventions)
    phoneme_target: Optional[str] = None
    phoneme_accuracy: Optional[float] = None


class RegularTutorPolicyDecision(BaseModel):
    """Immutable server-owned policy decision made before any provider call."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    policy_version: str = REGULAR_TUTOR_POLICY_CANDIDATE_V1
    answer_state: TutorAnswerState
    decision_context: TutorDecisionContext
    response_purpose: TutorResponsePurpose
    selected_tool: TutorToolName | None = None
    allowed_tools: tuple[TutorToolName, ...] = ()
    reason_code: str = Field(min_length=1, max_length=120)
    target_word: str = Field(min_length=1, max_length=80)
    fixed_tool_args: dict[str, JsonValue] = Field(default_factory=dict)
    provider_call_required: bool
    maximum_spoken_words: int = Field(ge=1, le=40)
    controller_selected: bool
    candidate_set_size: int = Field(ge=0)

    @model_validator(mode="after")
    def validate_policy_action(self) -> "RegularTutorPolicyDecision":
        if len(self.allowed_tools) != len(set(self.allowed_tools)):
            raise ValueError("allowed policy tools must be unique")
        if self.candidate_set_size != len(self.allowed_tools):
            raise ValueError("candidate_set_size must match allowed_tools")
        if self.selected_tool is not None and self.selected_tool not in self.allowed_tools:
            raise ValueError("selected tool must be in the allowed set")
        if self.controller_selected != (self.selected_tool is not None):
            raise ValueError("controller_selected must match an exact selected tool")
        if self.fixed_tool_args and self.selected_tool is None:
            raise ValueError("fixed tool arguments require an exact selected tool")
        if not self.provider_call_required and self.selected_tool not in {
            None,
            TutorToolName.CUE_VISUAL_ATTENTION,
        }:
            raise ValueError("candidate_v1 only permits direct visual cues or no-op")
        if self.answer_state == TutorAnswerState.RESOLVED and self.decision_context not in {
            TutorDecisionContext.POST_SUCCESS,
            TutorDecisionContext.DEFENSIVE_NOOP,
        }:
            raise ValueError("resolved policy decisions require a resolved context")
        if self.answer_state == TutorAnswerState.UNRESOLVED and self.decision_context in {
            TutorDecisionContext.POST_SUCCESS,
            TutorDecisionContext.DEFENSIVE_NOOP,
        }:
            raise ValueError("unresolved policy decisions require a struggle context")
        return self

    @property
    def policy_path(self) -> str:
        if not self.provider_call_required:
            return "direct"
        if self.controller_selected:
            return "controller_model"
        return "open_model"


@dataclass
class TutorSessionMemory:
    """Per-reading-session tutor memory (lightweight, bounded)."""

    # word_index -> list of tool names used on that specific word position
    tools_by_word_index: Dict[int, List[str]] = field(default_factory=dict)
    # recent (timestamp, word_index, expected_word, tool_name, reason)
    recent: Deque[Tuple[float, int, str, str, str]] = field(default_factory=lambda: deque(maxlen=30))
    # Active tutoring episode for the current word (Phase B: coach loop)
    active: Optional["ActiveIntervention"] = None
    # Response window: tracks when we're waiting for child to respond to tutor prompt
    response_window: Optional[ResponseWindow] = None

    def record(self, *, word_index: int, expected_word: str, tool_name: str, reason: str) -> None:
        self.tools_by_word_index.setdefault(word_index, []).append(tool_name)
        self.recent.append((time(), word_index, expected_word, tool_name, reason))

    def tools_used_for(self, word_index: int) -> List[str]:
        return self.tools_by_word_index.get(word_index, [])

    def tools_used_set_for(self, word_index: int) -> Set[str]:
        return set(self.tools_used_for(word_index))

    def prompt_summary(self, *, word_index: int, expected_word: str) -> str:
        used = self.tools_used_for(word_index)
        if not used:
            return f"No prior tutor interventions have been used yet for this word index {word_index} ('{expected_word}')."
        used_str = ", ".join(used[-6:])
        return (
            f"Prior tutor interventions for this word (index {word_index}, '{expected_word}') in order: {used_str}. "
            "Do not repeat the same exact explanation; build on what was already tried and keep it brief."
        )

    def clear_active(self) -> None:
        self.active = None

    # =========================================================================
    # Response Window Management
    # =========================================================================

    def open_response_window(
        self,
        tool_name: str,
        word_index: int,
        expected_word: str,
        payload: Dict[str, Any],
    ) -> None:
        """Open a response window for the given tool action.

        The window won't be active until activate_response_window() is called
        (when audio playback ends).
        """
        self.response_window = create_response_window_for_tool(
            tool_name=tool_name,
            word_index=word_index,
            expected_word=expected_word,
            payload=payload,
        )
        if self.response_window:
            logger.info(
                "RESPONSE_WINDOW: Opened tool=%s word_index=%s response_type=%s target_count=%s",
                tool_name,
                word_index,
                self.response_window.expected_response_type,
                len(self.response_window.expected_targets),
            )
        else:
            logger.debug(f"RESPONSE_WINDOW: No window created for tool={tool_name}")

    def activate_response_window(self) -> None:
        """Called when tutor audio playback ends - window is now truly active."""
        if self.response_window and not self.response_window.is_active:
            self.response_window.activate()

    def close_response_window(self, reason: str = "") -> None:
        """Close the response window."""
        if self.response_window:
            logger.info(
                "RESPONSE_WINDOW: Closed reason=%s tool=%s word_index=%s",
                reason,
                self.response_window.tool_name,
                self.response_window.word_index,
            )
        self.response_window = None

    def check_response_window(self, spoken: str, current_word_index: int) -> Tuple[bool, bool, str]:
        """Check if spoken utterance should be handled by response window.

        Args:
            spoken: The word/sound the child spoke
            current_word_index: The current word index (to verify we're still on same word)

        Returns:
            Tuple of (in_window: bool, matched: bool, match_type: str)
            - in_window: True if there's an active, non-expired window for this word
            - matched: True if spoken matches expected response
            - match_type: "exact", "fuzzy", "partial", or "none"
        """
        if not self.response_window:
            return False, False, ""

        # Check if window is for the current word
        if self.response_window.word_index != current_word_index:
            logger.debug(
                f"RESPONSE_WINDOW: Word index mismatch "
                f"(window={self.response_window.word_index}, current={current_word_index})"
            )
            self.close_response_window("word_index_mismatch")
            return False, False, ""

        # Check if window is active
        if not self.response_window.is_active:
            # Window exists but audio hasn't finished playing yet
            return False, False, ""

        # Check for timeout
        if self.response_window.is_expired():
            logger.info("RESPONSE_WINDOW: Expired (timeout)")
            self.close_response_window("timeout")
            return False, False, ""

        # Check for match
        matched, match_type = self.response_window.matches(spoken)
        return True, matched, match_type

    def set_active_from_response(self, *, word_index: int, expected_word: str, tool_name: str, payload: Dict[str, Any]) -> None:
        """Start/replace the active tutoring episode for a word based on the last tutor action."""
        if tool_name == "prompt_phonetic_sound":
            self.active = ActiveIntervention(
                word_index=word_index,
                expected_word=expected_word,
                tool_name=tool_name,
                grapheme=str(payload.get("grapheme", "") or ""),
                sound_label=str(payload.get("sound_label", "") or ""),
                stage="awaiting_sound_or_word",
            )
            return
        if tool_name == "model_blending_assist":
            segments = payload.get("segments")
            segs = [s for s in segments if isinstance(s, str) and s.strip()] if isinstance(segments, list) else []
            self.active = ActiveIntervention(
                word_index=word_index,
                expected_word=expected_word,
                tool_name=tool_name,
                segments=segs,
                stage="awaiting_word",
            )
            return
        if tool_name == "supply_word_model":
            self.active = ActiveIntervention(
                word_index=word_index,
                expected_word=expected_word,
                tool_name=tool_name,
                stage="awaiting_word",
            )
            return
        # Other tools do not create an active episode.
        self.active = None


def _norm(s: str) -> str:
    return "".join(c for c in (s or "").lower().strip() if c.isalnum())


@dataclass
class ActiveIntervention:
    """Tracks a multi-turn tutoring episode for a single word index."""

    word_index: int
    expected_word: str
    tool_name: str
    stage: str = "awaiting_word"  # awaiting_sound_or_word|awaiting_word
    grapheme: str = ""
    sound_label: str = ""
    segments: List[str] = field(default_factory=list)
    sound_confirmed: bool = False
    updated_at: float = field(default_factory=time)

    def matches_sound_repeat(self, spoken_word: str) -> bool:
        """Return True if the child likely repeated the prompted sound/segment."""
        sw = _norm(spoken_word)
        if not sw:
            return False

        # If they actually said the whole word, this isn't "sound repeat" behavior.
        expected = _norm(self.expected_word)
        if expected and sw == expected:
            return False

        g = _norm(self.grapheme)
        sl = _norm(self.sound_label)

        candidates = {c for c in (g, sl) if c}
        if sw in candidates:
            return True

        # Allow near-matches for ASR quirks (e.g., 'cue' vs 'kyoo' is hard, but
        # we can still catch 'cu' vs 'cue' and minor typos).
        for c in candidates:
            if not c:
                continue
            if SequenceMatcher(None, sw, c).ratio() >= 0.86:
                return True

        # Also accept if they said a short token that starts with the grapheme letters.
        if g and len(sw) <= max(4, len(g) + 1) and sw.startswith(g):
            return True
        return False

    def mark_progress(self) -> None:
        self.sound_confirmed = True
        self.stage = "awaiting_word"
        self.updated_at = time()


def _base_rung(*, attempts: int, error_type: str) -> int:
    """Determine the base rung on the intervention ladder.

    With the enhanced ladder that prioritizes transferable learning:
    - Rung 0: cue_visual_attention (first hesitation)
    - Rung 1: prompt_decoding_strategy (teach pattern)
    - Rung 2: teach_by_analogy (use known words)
    - Rung 3: teach_word_family
    - Rung 4: prompt_phonetic_sound
    - Rung 5: routine_morpheme_breakdown
    - Rung 6: model_blending_assist
    - Rung 7: supply_word_model (last resort)
    """
    et = (error_type or "").strip().lower()

    # Hesitation: just show the word, no heavy intervention
    if et == "hesitation" or "hesitation" in et:
        return 0

    # First attempt: visual cue only
    if attempts <= 1:
        return 0

    # Second attempt: try pattern-based teaching
    # This is where smart selection kicks in (rung 1 = prompt_decoding_strategy)
    if attempts == 2:
        return 1

    # Third attempt: continue with pattern-based approaches
    if attempts == 3:
        return 2

    # Fourth attempt: move to phoneme-level and blending
    if attempts == 4:
        return 4

    # Fifth+ attempts: move towards giving the word
    return 6


def _get_smart_tool_suggestion(
    word: str,
    used_tools: Set[str],
) -> Optional[str]:
    """Get smart tool suggestion based on word characteristics.

    Uses concept_tracker to analyze the word and suggest the best
    transferable teaching approach.

    Returns tool name or None if no specific suggestion.
    """
    try:
        from .concept_tracker import get_teaching_suggestion
        suggestion = get_teaching_suggestion(word)

        # Check what patterns were detected
        has_phonics_rule = "phonics_rule" in suggestion
        has_analogy = "analogy" in suggestion
        has_morphemes = "morphemes" in suggestion

        logger.debug(
            "SMART_SELECTION: word_length=%s phonics_rule=%s analogy=%s morphemes=%s",
            len(word),
            has_phonics_rule,
            has_analogy,
            has_morphemes,
        )

        # Priority order based on what's available and not yet tried
        if has_phonics_rule and "prompt_decoding_strategy" not in used_tools:
            return "prompt_decoding_strategy"

        if has_analogy and "teach_by_analogy" not in used_tools:
            return "teach_by_analogy"

        # Check if word belongs to a word family
        word_concepts = suggestion.get("concepts", [])
        has_word_family = any(ct == "word_family" for ct, _ in word_concepts)
        if has_word_family and "teach_word_family" not in used_tools:
            return "teach_word_family"

        if has_morphemes and "routine_morpheme_breakdown" not in used_tools:
            return "routine_morpheme_breakdown"

        return None

    except Exception as e:
        log_sanitized_exception(
            logger,
            "Smart selection failed",
            e,
            level=logging.WARNING,
        )
        return None


def choose_intervention(
    *,
    memory: TutorSessionMemory,
    word_index: int,
    expected_word: str,
    attempts: int,
    error_type: str,
    azure_insights: Optional["WordAssessment"] = None,
    concept_tracker: Optional[Any] = None,
) -> InterventionDecision:
    """Choose the next intervention with smart selection.

    Enhanced ladder that prioritizes TRANSFERABLE learning:
    1. First, try to find a teachable pattern (phonics rule, analogy, morpheme)
    2. Fall back to phoneme-level instruction if no pattern applies
    3. Use Azure insights to target specific weak sounds

    Args:
        memory: Session memory tracking tools used
        word_index: Index of the current word
        expected_word: The word the child is trying to read
        attempts: Number of attempts on this word
        error_type: Type of error (hesitation, mispronunciation, etc.)
        azure_insights: Optional pronunciation assessment
        concept_tracker: Optional ConceptTracker for mastery-aware selection

    Returns:
        InterventionDecision with chosen tool and context
    """
    start = _base_rung(attempts=attempts, error_type=error_type)
    used = memory.tools_used_set_for(word_index)

    logger.info(
        "INTERVENTION CHOICE: word_index=%s attempts=%s error_type=%s base_rung=%s used_tools=%s",
        word_index,
        attempts,
        error_type,
        start,
        used,
    )

    # Extract Azure insights for phoneme targeting
    phoneme_target: Optional[str] = None
    phoneme_accuracy: Optional[float] = None

    if azure_insights:
        weakest = azure_insights.weakest_phoneme
        if weakest:
            phoneme_target = weakest.phoneme
            phoneme_accuracy = weakest.accuracy_score
            logger.info(
                "AZURE INSIGHTS: overall_accuracy=%.0f%% weakest_accuracy=%.0f%% weak_phoneme_count=%s",
                azure_insights.accuracy_score,
                phoneme_accuracy,
                len(azure_insights.weak_phonemes),
            )

    chosen = None
    reason = f"PhaseA_Ladder: attempts={attempts}, error_type={error_type}, base_rung={start}"

    # SMART SELECTION: For 2+ attempts, try to find a transferable teaching approach first
    if attempts >= 2 and start >= 1:
        # Try smart selection based on word characteristics
        smart_suggestion = _get_smart_tool_suggestion(expected_word, used)

        if smart_suggestion and smart_suggestion not in used:
            chosen = smart_suggestion
            reason += f" | SMART_SELECTION: {smart_suggestion} (pattern-based)"
            logger.info(f"SMART SELECTION chose: {chosen}")

        # Also check concept tracker for mastery-aware suggestion
        if not chosen and concept_tracker:
            try:
                tracker_suggestion = concept_tracker.suggest_intervention_type(expected_word)
                if tracker_suggestion and tracker_suggestion not in used:
                    chosen = tracker_suggestion
                    reason += f" | CONCEPT_TRACKER: {tracker_suggestion}"
                    logger.info(f"CONCEPT TRACKER suggested: {chosen}")
            except Exception as e:
                log_sanitized_exception(
                    logger,
                    "Concept tracker suggestion failed",
                    e,
                    level=logging.WARNING,
                )

    # Fall back to ladder-based selection if no smart choice
    if not chosen:
        for rung in range(start, len(LADDER)):
            if LADDER[rung] not in used:
                chosen = LADDER[rung]
                break

    if chosen is None:
        chosen = "supply_word_model"

    logger.info(
        f"INTERVENTION CHOSEN: {chosen} "
        f"(base_rung={start}, smart_selected={chosen in TRANSFER_TOOL_NAMES})"
    )

    if azure_insights and phoneme_target:
        reason += f" | Azure: target '{phoneme_target}' ({phoneme_accuracy:.0f}%)"

    # For the simplest/fastest cue, we can skip the LLM entirely
    if chosen == "cue_visual_attention":
        return InterventionDecision(
            tool_name=chosen,
            reason=reason,
            args={
                "word": expected_word,
                "style": "pulse",
                "display_word_large": True,
            },
            phoneme_target=phoneme_target,
            phoneme_accuracy=phoneme_accuracy,
        )

    # For transfer tools, include pattern info in decision context
    args: Optional[Dict[str, Any]] = None

    if chosen in TRANSFER_TOOL_NAMES:
        try:
            from .concept_tracker import get_teaching_suggestion
            suggestion = get_teaching_suggestion(expected_word)

            if chosen == "prompt_decoding_strategy" and "phonics_rule" in suggestion:
                rule_info = suggestion["phonics_rule"]
                args = {
                    "word": expected_word,
                    "strategy": rule_info.get("strategy", ""),
                    "explanation": rule_info.get("explanation", ""),
                    "pattern_highlight": rule_info.get("pattern_highlight", ""),
                }
                reason += f" | Pattern: {rule_info.get('strategy', 'unknown')}"

            elif chosen == "teach_by_analogy" and "analogy" in suggestion:
                analogy_info = suggestion["analogy"]
                args = {
                    "target_word": expected_word,
                    "known_word": analogy_info.get("known_word", ""),
                    "shared_pattern": analogy_info.get("pattern", ""),
                    "explanation": f"If you can read '{analogy_info.get('known_word', '')}', you can read '{expected_word}'!",
                }
                reason += f" | Analogy: {analogy_info.get('known_word', '')} -> {expected_word}"

            elif chosen == "routine_morpheme_breakdown" and "morphemes" in suggestion:
                morph_info = suggestion["morphemes"]
                args = {
                    "word": expected_word,
                    "prefix": morph_info.get("prefix", ""),
                    "root": morph_info.get("root", expected_word),
                    "suffix": morph_info.get("suffix", ""),
                    "prefix_meaning": morph_info.get("prefix_meaning", ""),
                    "suffix_meaning": morph_info.get("suffix_meaning", ""),
                }
                reason += f" | Morphemes: {morph_info}"

        except Exception as e:
            log_sanitized_exception(
                logger,
                f"Failed to get pattern info tool={chosen}",
                e,
                level=logging.WARNING,
            )

    return InterventionDecision(
        tool_name=chosen,
        reason=reason,
        args=args,
        phoneme_target=phoneme_target,
        phoneme_accuracy=phoneme_accuracy,
    )


def _policy_fixed_args(
    tool: TutorToolName,
    *,
    target_word: str,
    intervention: InterventionDecision | None,
) -> dict[str, JsonValue]:
    # Narration must remain inside the provider's bounded sentence contract (or
    # the server fallback), never in fixed arguments copied from legacy helpers.
    source_args = intervention.args if intervention and intervention.args else {}
    fixed: dict[str, JsonValue] = {
        name: value
        for name, value in dict(source_args).items()
        if name not in {"explanation", "message", "say_this"}
    }
    target_field = {
        TutorToolName.TEACH_BY_ANALOGY: "target_word",
        TutorToolName.TEACH_WORD_FAMILY: "target_word",
        TutorToolName.CONTRAST_MINIMAL_PAIRS: "target_word",
        TutorToolName.ROUTINE_WORD_CHAINING: "start_word",
    }.get(tool, "word")
    if tool != TutorToolName.PROVIDE_GROWTH_FEEDBACK:
        fixed[target_field] = target_word
    if tool == TutorToolName.CUE_VISUAL_ATTENTION:
        fixed.update({"style": "pulse", "display_word_large": True})
    elif tool == TutorToolName.NORMALIZE_STRUGGLE:
        fixed["message"] = "This word is tricky. Let's take it one step at a time."
    elif (
        tool == TutorToolName.PROMPT_PHONETIC_SOUND
        and intervention
        and intervention.phoneme_target
    ):
        fixed["grapheme"] = intervention.phoneme_target
    return fixed


def choose_regular_tutor_policy(
    *,
    memory: TutorSessionMemory,
    word_index: int,
    expected_word: str,
    attempts: int,
    error_type: str,
    child_age: int | None,
    answer_state: TutorAnswerState = TutorAnswerState.UNRESOLVED,
    decision_context: TutorDecisionContext | None = None,
    azure_insights: Optional["WordAssessment"] = None,
    concept_tracker: Optional[Any] = None,
) -> RegularTutorPolicyDecision:
    """Choose candidate-v1 ownership, context, and a bounded provider contract."""

    budget = maximum_audible_words(child_age)
    if answer_state == TutorAnswerState.RESOLVED:
        resolved_context = decision_context or TutorDecisionContext.DEFENSIVE_NOOP
        if resolved_context == TutorDecisionContext.POST_SUCCESS:
            return RegularTutorPolicyDecision(
                answer_state=answer_state,
                decision_context=resolved_context,
                response_purpose=TutorResponsePurpose.CONFIRMATION,
                allowed_tools=(TutorToolName.PROVIDE_GROWTH_FEEDBACK,),
                reason_code="post_success_lightweight",
                target_word=expected_word,
                provider_call_required=True,
                maximum_spoken_words=budget,
                controller_selected=False,
                candidate_set_size=1,
            )
        return RegularTutorPolicyDecision(
            answer_state=answer_state,
            decision_context=TutorDecisionContext.DEFENSIVE_NOOP,
            response_purpose=TutorResponsePurpose.NOOP,
            reason_code="resolved_defensive_noop",
            target_word=expected_word,
            provider_call_required=False,
            maximum_spoken_words=budget,
            controller_selected=False,
            candidate_set_size=0,
        )

    normalized_error = (error_type or "").strip().casefold()
    context = decision_context or (
        TutorDecisionContext.COACH_PROGRESS
        if normalized_error in {"interventionprogress", "responsematched"}
        else TutorDecisionContext.STRUGGLE
    )
    used = memory.tools_used_set_for(word_index)
    intervention: InterventionDecision | None = None
    if context == TutorDecisionContext.COACH_PROGRESS:
        selected = next(
            (
                tool
                for tool in (
                    TutorToolName.MODEL_BLENDING_ASSIST,
                    TutorToolName.CUE_VISUAL_ATTENTION,
                    TutorToolName.PROMPT_PHONETIC_SOUND,
                    TutorToolName.PROMPT_DECODING_STRATEGY,
                )
                if tool.value not in used
            ),
            TutorToolName.SUPPLY_WORD_MODEL,
        )
        reason_code = "coach_progress_blend"
        purpose = TutorResponsePurpose.INSTRUCTION
    elif "frustrat" in normalized_error and TutorToolName.NORMALIZE_STRUGGLE.value not in used:
        selected = TutorToolName.NORMALIZE_STRUGGLE
        reason_code = "frustration_normalize"
        purpose = TutorResponsePurpose.NORMALIZATION
    elif attempts >= 5 and TutorToolName.SUPPLY_WORD_MODEL.value not in used:
        selected = TutorToolName.SUPPLY_WORD_MODEL
        reason_code = "terminal_supply"
        purpose = TutorResponsePurpose.TERMINAL_MODEL
    elif attempts == 2 and not (
        azure_insights and azure_insights.weakest_phoneme
    ):
        bounded = tuple(
            tool
            for tool in (
                TutorToolName.PROMPT_DECODING_STRATEGY,
                TutorToolName.PROMPT_PHONETIC_SOUND,
            )
            if tool.value not in used
        )
        if len(bounded) > 1:
            return RegularTutorPolicyDecision(
                answer_state=answer_state,
                decision_context=context,
                response_purpose=TutorResponsePurpose.INSTRUCTION,
                allowed_tools=bounded,
                reason_code="attempt2_bounded_pattern_or_sound",
                target_word=expected_word,
                provider_call_required=True,
                maximum_spoken_words=budget,
                controller_selected=False,
                candidate_set_size=len(bounded),
            )
        if len(bounded) == 1:
            selected = bounded[0]
            reason_code = f"ladder_{selected.value}"
            purpose = TutorResponsePurpose.INSTRUCTION
        else:
            selected = TutorToolName.MODEL_BLENDING_ASSIST
            reason_code = "ladder_model_blending_assist"
            purpose = TutorResponsePurpose.INSTRUCTION
    else:
        if attempts <= 1:
            candidates = (
                TutorToolName.CUE_VISUAL_ATTENTION,
                TutorToolName.PROMPT_DECODING_STRATEGY,
            )
        elif attempts == 2:
            candidates = (
                (
                    TutorToolName.PROMPT_PHONETIC_SOUND
                    if azure_insights and azure_insights.weakest_phoneme
                    else TutorToolName.PROMPT_DECODING_STRATEGY
                ),
                TutorToolName.PROMPT_PHONETIC_SOUND,
                TutorToolName.MODEL_BLENDING_ASSIST,
            )
        elif attempts == 3:
            candidates = (
                TutorToolName.MODEL_BLENDING_ASSIST,
                TutorToolName.TEACH_WORD_FAMILY,
                TutorToolName.TEACH_BY_ANALOGY,
                TutorToolName.PROMPT_PHONETIC_SOUND,
            )
        else:
            candidates = (
                TutorToolName.PROMPT_PHONETIC_SOUND,
                TutorToolName.MODEL_BLENDING_ASSIST,
                TutorToolName.TEACH_WORD_FAMILY,
                TutorToolName.TEACH_BY_ANALOGY,
                TutorToolName.PROMPT_DECODING_STRATEGY,
            )
        selected = next(
            (candidate for candidate in candidates if candidate.value not in used),
            TutorToolName.SUPPLY_WORD_MODEL,
        )
        reason_code = f"ladder_{selected.value}"
        purpose = TutorResponsePurpose.INSTRUCTION

    fixed_args = _policy_fixed_args(
        selected,
        target_word=expected_word,
        intervention=intervention,
    )
    direct = selected == TutorToolName.CUE_VISUAL_ATTENTION
    return RegularTutorPolicyDecision(
        answer_state=answer_state,
        decision_context=context,
        response_purpose=purpose,
        selected_tool=selected,
        allowed_tools=(selected,),
        reason_code=reason_code,
        target_word=expected_word,
        fixed_tool_args=fixed_args,
        provider_call_required=not direct,
        maximum_spoken_words=budget,
        controller_selected=True,
        candidate_set_size=1,
    )


__all__ = [
    # Response Window System
    "ResponseWindow",
    "create_response_window_for_tool",
    # Phase A
    "TutorSessionMemory",
    "InterventionDecision",
    "RegularTutorPolicyDecision",
    "choose_intervention",
    "choose_regular_tutor_policy",
    # Phase B Episode System
    "ExpectedResponse",
    "EpisodeStep",
    "TutoringEpisode",
    "create_phonics_episode",
    "should_exit_episode",
]
