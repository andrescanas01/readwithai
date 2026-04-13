"""Graphiti client wrapper for the reading tutor knowledge graph.

Provides a high-level interface for:
- Logging reading session episodes
- Recording struggles and mastery
- Querying child learning history
- Generating personalized tutor context
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from graphiti_core import Graphiti
from graphiti_core.nodes import EpisodeType

from .schema import (
    EDGE_TYPE_MAP,
    EDGE_TYPES,
    ENTITY_TYPES,
    MasteryLevel,
    TrendDirection,
)

logger = logging.getLogger(__name__)


class ReadingTutorMemory:
    """High-level wrapper for Graphiti knowledge graph operations.

    Handles all memory operations for the reading tutor:
    - Episode logging (reading sessions, struggles, successes)
    - Context retrieval for tutor prompts
    - Trend analysis for learning progress
    """

    def __init__(
        self,
        neo4j_uri: str = "bolt://localhost:7687",
        neo4j_user: str = "neo4j",
        neo4j_password: str = "readwithai_dev",
    ):
        """Initialize the Graphiti client.

        Args:
            neo4j_uri: Neo4j connection URI
            neo4j_user: Neo4j username
            neo4j_password: Neo4j password
        """
        self._neo4j_uri = neo4j_uri
        self._neo4j_user = neo4j_user
        self._neo4j_password = neo4j_password
        self._client: Optional[Graphiti] = None
        self._initialized = False
        self._child_nodes: Dict[str, str] = {}  # child_id -> node_uuid

    async def initialize(self) -> None:
        """Initialize the Graphiti client and connection.

        Should be called once at application startup.
        """
        if self._initialized:
            return

        try:
            self._client = Graphiti(
                self._neo4j_uri,
                self._neo4j_user,
                self._neo4j_password,
            )
            self._initialized = True
            logger.info(
                f"ReadingTutorMemory initialized with Neo4j at {self._neo4j_uri}"
            )
        except Exception as e:
            logger.error(f"Failed to initialize Graphiti client: {e}")
            raise

    async def close(self) -> None:
        """Close the Graphiti client connection."""
        if self._client:
            await self._client.close()
            self._initialized = False
            logger.info("ReadingTutorMemory connection closed")

    def _ensure_initialized(self) -> None:
        """Ensure the client is initialized."""
        if not self._initialized or not self._client:
            raise RuntimeError(
                "ReadingTutorMemory not initialized. Call initialize() first."
            )

    # =========================================================================
    # Episode Logging
    # =========================================================================

    async def log_reading_attempt(
        self,
        child_id: str,
        target_word: str,
        transcription: str,
        is_correct: bool,
        phonemes_involved: Optional[List[str]] = None,
        applicable_rule: Optional[str] = None,
        story_title: Optional[str] = None,
        session_id: Optional[str] = None,
    ) -> None:
        """Log a single word reading attempt as an episode.

        Args:
            child_id: Unique identifier for the child
            target_word: The word the child was trying to read
            transcription: What the child actually said (ASR result)
            is_correct: Whether the attempt was correct
            phonemes_involved: Optional list of phonemes in the word
            applicable_rule: Optional phonics rule that applies
            story_title: Optional title of the story being read
            session_id: Optional session identifier
        """
        self._ensure_initialized()

        result = "correct" if is_correct else "struggled"
        phonemes_str = ", ".join(phonemes_involved) if phonemes_involved else "none"
        rule_str = applicable_rule or "none"

        episode_body = f"""
Child {child_id} attempted to read the word '{target_word}'.
Child said: "{transcription}"
Result: {result}
Phonemes involved: {phonemes_str}
Applicable reading rule: {rule_str}
"""

        if story_title:
            episode_body = f"Story: {story_title}\n" + episode_body

        try:
            await self._client.add_episode(
                name=f"Reading Attempt: {target_word}",
                episode_body=episode_body.strip(),
                source=EpisodeType.message,
                reference_time=datetime.now(),
                source_description=f"Reading session {session_id or 'unknown'}",
                entity_types=ENTITY_TYPES,
                edge_types=EDGE_TYPES,
                edge_type_map=EDGE_TYPE_MAP,
            )
            logger.debug(
                f"Logged reading attempt: child={child_id}, word={target_word}, "
                f"correct={is_correct}"
            )
        except Exception as e:
            logger.error(f"Failed to log reading attempt: {e}")

    async def log_phoneme_struggle(
        self,
        child_id: str,
        phoneme: str,
        substitution: Optional[str] = None,
        word_context: Optional[str] = None,
    ) -> None:
        """Log a specific phoneme struggle.

        Args:
            child_id: Unique identifier for the child
            phoneme: The phoneme the child struggled with (e.g., "th", "sh")
            substitution: What sound the child made instead (e.g., "d" for "th")
            word_context: The word where the struggle occurred
        """
        self._ensure_initialized()

        sub_str = f", producing '{substitution}' instead" if substitution else ""
        word_str = f" in the word '{word_context}'" if word_context else ""

        episode_body = f"""
Child {child_id} struggled with the '{phoneme}' sound{word_str}{sub_str}.
This indicates difficulty with the '{phoneme}' phoneme.
"""

        if substitution:
            episode_body += f"\nCommon confusion pattern: '{phoneme}' -> '{substitution}'"

        try:
            await self._client.add_episode(
                name=f"Phoneme Struggle: {phoneme}",
                episode_body=episode_body.strip(),
                source=EpisodeType.message,
                reference_time=datetime.now(),
                source_description="Phoneme tracking",
                entity_types=ENTITY_TYPES,
                edge_types=EDGE_TYPES,
                edge_type_map=EDGE_TYPE_MAP,
            )
            logger.debug(
                f"Logged phoneme struggle: child={child_id}, phoneme={phoneme}"
            )
        except Exception as e:
            logger.error(f"Failed to log phoneme struggle: {e}")

    async def log_rule_application(
        self,
        child_id: str,
        rule_name: str,
        word: str,
        was_successful: bool,
        teaching_method: Optional[str] = None,
    ) -> None:
        """Log when a child applies (or fails to apply) a reading rule.

        Args:
            child_id: Unique identifier for the child
            rule_name: Name of the rule (e.g., "silent_e", "vowel_team_ai")
            word: The word where the rule was applied
            was_successful: Whether the child applied it correctly
            teaching_method: How the rule was taught (if intervention occurred)
        """
        self._ensure_initialized()

        result = "successfully applied" if was_successful else "struggled with"
        method_str = (
            f"\nTeaching method used: {teaching_method}" if teaching_method else ""
        )

        episode_body = f"""
Child {child_id} {result} the '{rule_name}' reading rule while reading '{word}'.
{method_str}
"""

        try:
            await self._client.add_episode(
                name=f"Rule Application: {rule_name}",
                episode_body=episode_body.strip(),
                source=EpisodeType.message,
                reference_time=datetime.now(),
                source_description="Reading rule tracking",
                entity_types=ENTITY_TYPES,
                edge_types=EDGE_TYPES,
                edge_type_map=EDGE_TYPE_MAP,
            )
            logger.debug(
                f"Logged rule application: child={child_id}, rule={rule_name}, "
                f"success={was_successful}"
            )
        except Exception as e:
            logger.error(f"Failed to log rule application: {e}")

    async def log_teaching_intervention(
        self,
        child_id: str,
        tool_name: str,
        target_word: str,
        was_effective: bool,
        details: Optional[str] = None,
    ) -> None:
        """Log when a teaching intervention is used.

        Args:
            child_id: Unique identifier for the child
            tool_name: Name of the tutoring tool used
            target_word: The word being taught
            was_effective: Whether the child succeeded after intervention
            details: Additional details about the intervention
        """
        self._ensure_initialized()

        result = "child succeeded afterward" if was_effective else "child still struggled"
        details_str = f"\nDetails: {details}" if details else ""

        episode_body = f"""
Teaching intervention for child {child_id}:
- Tool used: {tool_name}
- Target word: '{target_word}'
- Outcome: {result}
{details_str}
"""

        try:
            await self._client.add_episode(
                name=f"Teaching: {tool_name} for '{target_word}'",
                episode_body=episode_body.strip(),
                source=EpisodeType.message,
                reference_time=datetime.now(),
                source_description="Teaching intervention",
                entity_types=ENTITY_TYPES,
                edge_types=EDGE_TYPES,
                edge_type_map=EDGE_TYPE_MAP,
            )
            logger.debug(
                f"Logged teaching intervention: child={child_id}, tool={tool_name}"
            )
        except Exception as e:
            logger.error(f"Failed to log teaching intervention: {e}")

    async def log_session_summary(
        self,
        child_id: str,
        session_id: str,
        story_title: str,
        words_attempted: int,
        words_correct: int,
        duration_seconds: int,
        struggles: List[str],
        successes: List[str],
    ) -> None:
        """Log a complete session summary as an episode.

        Args:
            child_id: Unique identifier for the child
            session_id: Session identifier
            story_title: Title of the story read
            words_attempted: Total words attempted
            words_correct: Total words correct
            duration_seconds: Session duration in seconds
            struggles: List of concepts child struggled with
            successes: List of concepts child demonstrated mastery of
        """
        self._ensure_initialized()

        accuracy = (words_correct / words_attempted * 100) if words_attempted > 0 else 0
        struggles_str = ", ".join(struggles) if struggles else "none noted"
        successes_str = ", ".join(successes) if successes else "none noted"

        episode_body = f"""
Reading session completed for child {child_id}.
Story: {story_title}
Duration: {duration_seconds // 60} minutes {duration_seconds % 60} seconds
Words attempted: {words_attempted}
Words correct: {words_correct}
Accuracy: {accuracy:.1f}%
Areas of struggle: {struggles_str}
Areas of success: {successes_str}
"""

        try:
            await self._client.add_episode(
                name=f"Session Summary: {story_title}",
                episode_body=episode_body.strip(),
                source=EpisodeType.message,
                reference_time=datetime.now(),
                source_description=f"Session {session_id}",
                entity_types=ENTITY_TYPES,
                edge_types=EDGE_TYPES,
                edge_type_map=EDGE_TYPE_MAP,
            )
            logger.info(
                f"Logged session summary: child={child_id}, story={story_title}, "
                f"accuracy={accuracy:.1f}%"
            )
        except Exception as e:
            logger.error(f"Failed to log session summary: {e}")

    # =========================================================================
    # Context Retrieval
    # =========================================================================

    async def get_child_context(
        self,
        child_id: str,
        query: Optional[str] = None,
        num_results: int = 10,
    ) -> List[Dict[str, Any]]:
        """Get relevant context about a child for tutor prompts.

        Args:
            child_id: Unique identifier for the child
            query: Optional specific query (e.g., "struggles with th sounds")
            num_results: Maximum number of results to return

        Returns:
            List of relevant facts about the child
        """
        self._ensure_initialized()

        search_query = query or f"What does child {child_id} struggle with and what have they mastered?"

        try:
            # Get child's node UUID if we have it cached
            center_node = self._child_nodes.get(child_id)

            if center_node:
                results = await self._client.search(
                    search_query,
                    center_node_uuid=center_node,
                    num_results=num_results,
                )
            else:
                results = await self._client.search(
                    search_query,
                    num_results=num_results,
                )

            # Convert results to dictionaries
            facts = []
            for edge in results:
                facts.append(
                    {
                        "fact": edge.fact,
                        "uuid": edge.uuid,
                        "valid_at": getattr(edge, "valid_at", None),
                        "invalid_at": getattr(edge, "invalid_at", None),
                    }
                )

            return facts

        except Exception as e:
            logger.error(f"Failed to get child context: {e}")
            return []

    async def get_struggles_summary(
        self,
        child_id: str,
        num_results: int = 5,
    ) -> str:
        """Get a formatted summary of child's struggles for the tutor prompt.

        Args:
            child_id: Unique identifier for the child
            num_results: Maximum number of struggles to include

        Returns:
            Formatted string for inclusion in tutor system prompt
        """
        self._ensure_initialized()

        try:
            results = await self._client.search(
                f"What phonemes, sounds, and reading rules does child {child_id} struggle with?",
                num_results=num_results,
            )

            if not results:
                return ""

            lines = ["KNOWN STRUGGLES (from memory):"]
            for edge in results:
                lines.append(f"- {edge.fact}")

            return "\n".join(lines)

        except Exception as e:
            logger.error(f"Failed to get struggles summary: {e}")
            return ""

    async def get_mastery_summary(
        self,
        child_id: str,
        num_results: int = 5,
    ) -> str:
        """Get a formatted summary of child's mastered concepts.

        Args:
            child_id: Unique identifier for the child
            num_results: Maximum number of mastered concepts to include

        Returns:
            Formatted string for inclusion in tutor system prompt
        """
        self._ensure_initialized()

        try:
            results = await self._client.search(
                f"What phonemes, sounds, and reading rules has child {child_id} mastered?",
                num_results=num_results,
            )

            if not results:
                return ""

            lines = ["MASTERED CONCEPTS (from memory):"]
            for edge in results:
                lines.append(f"- {edge.fact}")

            return "\n".join(lines)

        except Exception as e:
            logger.error(f"Failed to get mastery summary: {e}")
            return ""

    async def get_tutor_context(
        self,
        child_id: str,
        current_word: Optional[str] = None,
    ) -> str:
        """Get complete context for the tutor about this child.

        Combines struggles, mastery, and word-specific context.

        Args:
            child_id: Unique identifier for the child
            current_word: Optional current word being read

        Returns:
            Complete formatted context for tutor system prompt
        """
        self._ensure_initialized()

        sections = []

        # Get struggles
        struggles = await self.get_struggles_summary(child_id)
        if struggles:
            sections.append(struggles)

        # Get mastery
        mastery = await self.get_mastery_summary(child_id)
        if mastery:
            sections.append(mastery)

        # Get word-specific context if provided
        if current_word:
            try:
                results = await self._client.search(
                    f"Has child {child_id} seen the word '{current_word}' before? "
                    f"What patterns in '{current_word}' might they struggle with?",
                    num_results=3,
                )
                if results:
                    sections.append(f"WORD CONTEXT ('{current_word}'):")
                    for edge in results:
                        sections.append(f"- {edge.fact}")
            except Exception as e:
                logger.error(f"Failed to get word context: {e}")

        if not sections:
            return ""

        return "\n\n".join(sections)

    # =========================================================================
    # Analysis
    # =========================================================================

    async def get_learning_trend(
        self,
        child_id: str,
        concept: str,
    ) -> TrendDirection:
        """Analyze the learning trend for a specific concept.

        Args:
            child_id: Unique identifier for the child
            concept: The concept to analyze (e.g., "th sound", "silent_e rule")

        Returns:
            TrendDirection indicating improvement status
        """
        self._ensure_initialized()

        try:
            results = await self._client.search(
                f"How has child {child_id}'s performance with {concept} changed over time?",
                num_results=10,
            )

            if len(results) < 2:
                return TrendDirection.NEW

            # Simple heuristic: look for improvement keywords in recent facts
            recent_facts = [edge.fact.lower() for edge in results[:5]]
            improving_keywords = ["improved", "mastered", "better", "success"]
            declining_keywords = ["struggled", "difficulty", "worse", "failed"]

            improve_count = sum(
                1 for fact in recent_facts if any(kw in fact for kw in improving_keywords)
            )
            decline_count = sum(
                1 for fact in recent_facts if any(kw in fact for kw in declining_keywords)
            )

            if improve_count > decline_count:
                return TrendDirection.IMPROVING
            elif decline_count > improve_count:
                return TrendDirection.DECLINING
            else:
                return TrendDirection.STABLE

        except Exception as e:
            logger.error(f"Failed to get learning trend: {e}")
            return TrendDirection.NEW


# Module-level singleton instance
_memory_instance: Optional[ReadingTutorMemory] = None


async def get_memory() -> ReadingTutorMemory:
    """Get the global ReadingTutorMemory instance.

    Creates and initializes the instance if it doesn't exist.

    Returns:
        Initialized ReadingTutorMemory instance
    """
    global _memory_instance

    if _memory_instance is None:
        from ..config import get_settings

        settings = get_settings()

        # Check if memory is enabled
        if not getattr(settings, "memory_enabled", False):
            raise RuntimeError("Memory system is not enabled. Set MEMORY_ENABLED=true")

        _memory_instance = ReadingTutorMemory(
            neo4j_uri=getattr(settings, "neo4j_uri", "bolt://localhost:7687"),
            neo4j_user=getattr(settings, "neo4j_user", "neo4j"),
            neo4j_password=getattr(settings, "neo4j_password", "readwithai_dev"),
        )
        await _memory_instance.initialize()

    return _memory_instance


async def close_memory() -> None:
    """Close the global ReadingTutorMemory instance."""
    global _memory_instance

    if _memory_instance is not None:
        await _memory_instance.close()
        _memory_instance = None


__all__ = [
    "ReadingTutorMemory",
    "get_memory",
    "close_memory",
]
