"""Concept mastery tracking for transferable reading skills.

Based on Castles et al. (2018) "Ending the Reading Wars" - tracks which phonics rules,
word families, and morphemes the child has demonstrated understanding of. This enables
adaptive teaching that builds on existing knowledge.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from time import time
from typing import Any, Dict, List, Optional, Tuple

from .logging_utils import log_sanitized_exception

logger = logging.getLogger(__name__)

# Load knowledge base files
_DATA_DIR = Path(__file__).parent / "data"


def _load_json(filename: str) -> Dict[str, Any]:
    """Load a JSON file from the data directory."""
    try:
        with open(_DATA_DIR / filename, "r") as f:
            return json.load(f)
    except Exception as e:
        log_sanitized_exception(
            logger,
            f"Failed to load concept data file={filename}",
            e,
            level=logging.WARNING,
        )
        return {}


# Global knowledge bases (loaded once)
# Using dict.update() to modify in-place so imports get the populated data
WORD_FAMILIES: Dict[str, List[str]] = {}
MORPHEMES: Dict[str, Any] = {}
PHONICS_RULES: Dict[str, Any] = {}
_KNOWLEDGE_LOADED = False


def _ensure_knowledge_loaded() -> None:
    """Ensure knowledge bases are loaded."""
    global _KNOWLEDGE_LOADED

    if _KNOWLEDGE_LOADED:
        return

    # Use clear() + update() to modify dicts in-place
    # This ensures imported references see the populated data
    wf_data = _load_json("word_families.json")
    WORD_FAMILIES.clear()
    WORD_FAMILIES.update({k: v for k, v in wf_data.items() if not k.startswith("_")})

    morph_data = _load_json("morphemes.json")
    MORPHEMES.clear()
    MORPHEMES.update(morph_data)

    rules_data = _load_json("phonics_rules.json")
    PHONICS_RULES.clear()
    PHONICS_RULES.update({k: v for k, v in rules_data.items() if not k.startswith("_")})

    _KNOWLEDGE_LOADED = True

    logger.info(
        f"Knowledge bases loaded: {len(WORD_FAMILIES)} word families, "
        f"{len(MORPHEMES.get('prefixes', {}))} prefixes, "
        f"{len(MORPHEMES.get('suffixes', {}))} suffixes, "
        f"{len(PHONICS_RULES)} phonics rules"
    )


@dataclass
class ConceptMastery:
    """Tracks mastery of a single concept (phonics rule, word family, or morpheme)."""

    concept_type: str  # "phonics_rule" | "word_family" | "morpheme"
    concept_id: str  # e.g., "silent_e", "-at", "un-"
    times_taught: int = 0
    times_applied_successfully: int = 0
    times_applied_unsuccessfully: int = 0
    last_taught_at: float = 0.0
    last_success_at: float = 0.0
    words_practiced: List[str] = field(default_factory=list)

    @property
    def mastery_level(self) -> str:
        """Determine mastery level based on success ratio."""
        total_attempts = self.times_applied_successfully + self.times_applied_unsuccessfully
        if total_attempts == 0:
            return "not_practiced"
        ratio = self.times_applied_successfully / total_attempts
        if ratio >= 0.8 and total_attempts >= 3:
            return "mastered"
        if ratio >= 0.5:
            return "learning"
        return "needs_practice"

    @property
    def success_ratio(self) -> float:
        """Calculate success ratio."""
        total = self.times_applied_successfully + self.times_applied_unsuccessfully
        if total == 0:
            return 0.0
        return self.times_applied_successfully / total

    def record_teaching(self, word: str) -> None:
        """Record that this concept was taught."""
        self.times_taught += 1
        self.last_taught_at = time()
        if word and word not in self.words_practiced:
            self.words_practiced.append(word)

    def record_success(self, word: str) -> None:
        """Record successful application of this concept."""
        self.times_applied_successfully += 1
        self.last_success_at = time()
        if word and word not in self.words_practiced:
            self.words_practiced.append(word)

    def record_failure(self, word: str) -> None:
        """Record unsuccessful application of this concept."""
        self.times_applied_unsuccessfully += 1
        if word and word not in self.words_practiced:
            self.words_practiced.append(word)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "concept_type": self.concept_type,
            "concept_id": self.concept_id,
            "times_taught": self.times_taught,
            "times_applied_successfully": self.times_applied_successfully,
            "times_applied_unsuccessfully": self.times_applied_unsuccessfully,
            "mastery_level": self.mastery_level,
            "success_ratio": round(self.success_ratio, 2),
            "last_taught_at": self.last_taught_at,
            "words_practiced": self.words_practiced[-5:],  # Last 5 words
        }


@dataclass
class ConceptTracker:
    """Tracks concept mastery across a reading session.

    Enables adaptive teaching by:
    1. Identifying which concepts a child already knows
    2. Detecting patterns in mistakes
    3. Suggesting appropriate intervention strategies
    4. Building on concepts the child is learning
    """

    # Concept ID -> ConceptMastery
    concepts: Dict[str, ConceptMastery] = field(default_factory=dict)

    # Word -> list of concept IDs that apply to it
    word_concept_cache: Dict[str, List[str]] = field(default_factory=dict)

    def _get_or_create(self, concept_type: str, concept_id: str) -> ConceptMastery:
        """Get existing concept mastery or create new one."""
        key = f"{concept_type}:{concept_id}"
        if key not in self.concepts:
            self.concepts[key] = ConceptMastery(
                concept_type=concept_type,
                concept_id=concept_id,
            )
        return self.concepts[key]

    def record_concept_taught(
        self,
        concept_type: str,
        concept_id: str,
        word: str,
    ) -> None:
        """Record that a concept was taught for a word."""
        mastery = self._get_or_create(concept_type, concept_id)
        mastery.record_teaching(word)
        logger.info(
            "CONCEPT_TRACKER: Taught concept_type=%s times_taught=%s",
            concept_type,
            mastery.times_taught,
        )

    def record_word_success(self, word: str) -> None:
        """Record successful reading of a word - credits all applicable concepts."""
        concepts = self.detect_concepts_in_word(word)
        for concept_type, concept_id in concepts:
            mastery = self._get_or_create(concept_type, concept_id)
            mastery.record_success(word)
            logger.debug("CONCEPT_TRACKER: Success concept_type=%s", concept_type)

    def record_word_failure(self, word: str) -> None:
        """Record failed reading of a word - notes concepts that need work."""
        concepts = self.detect_concepts_in_word(word)
        for concept_type, concept_id in concepts:
            mastery = self._get_or_create(concept_type, concept_id)
            mastery.record_failure(word)
            logger.debug("CONCEPT_TRACKER: Failure concept_type=%s", concept_type)

    def detect_concepts_in_word(self, word: str) -> List[Tuple[str, str]]:
        """Detect which concepts apply to a given word.

        Returns list of (concept_type, concept_id) tuples.
        """
        if word in self.word_concept_cache:
            return [(t, i) for t, i in [c.split(":", 1) for c in self.word_concept_cache[word]]]

        _ensure_knowledge_loaded()
        word_lower = word.lower()
        concepts: List[Tuple[str, str]] = []

        # Check phonics rules
        concepts.extend(self._detect_phonics_rules(word_lower))

        # Check word families
        concepts.extend(self._detect_word_families(word_lower))

        # Check morphemes
        concepts.extend(self._detect_morphemes(word_lower))

        # Cache the result
        self.word_concept_cache[word] = [f"{t}:{i}" for t, i in concepts]

        return concepts

    def _detect_phonics_rules(self, word: str) -> List[Tuple[str, str]]:
        """Detect which phonics rules apply to a word."""
        rules: List[Tuple[str, str]] = []

        # Silent E pattern: CVCe
        if len(word) >= 4 and word[-1] == "e" and word[-2] not in "aeiou" and word[-3] in "aeiou":
            rules.append(("phonics_rule", "silent_e"))

        # Vowel teams
        vowel_teams = ["ai", "ay", "ea", "ee", "oa", "ow", "oo", "ou", "oi", "oy", "au", "aw", "ew", "ie", "ue"]
        for vt in vowel_teams:
            if vt in word:
                rules.append(("phonics_rule", f"vowel_team_{vt}"))

        # R-controlled vowels
        r_controlled = ["ar", "er", "ir", "or", "ur"]
        for rc in r_controlled:
            if rc in word:
                rules.append(("phonics_rule", f"r_controlled_{rc}"))

        # Consonant digraphs
        digraphs = ["sh", "ch", "th", "wh", "ck", "ng", "ph"]
        for dg in digraphs:
            if dg in word:
                rules.append(("phonics_rule", f"digraph_{dg}"))

        # Soft C (before e, i, y)
        if "c" in word:
            for i, c in enumerate(word):
                if c == "c" and i + 1 < len(word) and word[i + 1] in "eiy":
                    rules.append(("phonics_rule", "soft_c"))
                    break

        # Soft G (before e, i, y)
        if "g" in word:
            for i, c in enumerate(word):
                if c == "g" and i + 1 < len(word) and word[i + 1] in "eiy":
                    rules.append(("phonics_rule", "soft_g"))
                    break

        # Silent letters
        silent_patterns = [
            ("kn", "silent_k"),
            ("wr", "silent_w"),
            ("gn", "silent_g"),
            ("mb", "silent_b"),
        ]
        for pattern, rule_id in silent_patterns:
            if pattern in word:
                rules.append(("phonics_rule", rule_id))

        # Common consonant blends
        initial_blends = ["bl", "br", "cl", "cr", "dr", "fl", "fr", "gl", "gr", "pl", "pr", "sc", "sk", "sl", "sm", "sn", "sp", "st", "sw", "tr", "str", "spr", "scr"]
        for blend in initial_blends:
            if word.startswith(blend):
                rules.append(("phonics_rule", f"blend_{blend}"))
                break

        final_blends = ["nd", "nt", "mp", "nk", "ft", "lt", "st", "sk"]
        for blend in final_blends:
            if word.endswith(blend):
                rules.append(("phonics_rule", f"blend_{blend}"))
                break

        return rules

    def _detect_word_families(self, word: str) -> List[Tuple[str, str]]:
        """Detect which word families a word belongs to."""
        families: List[Tuple[str, str]] = []

        for family_pattern, family_words in WORD_FAMILIES.items():
            # Skip metadata keys
            if family_pattern.startswith("_"):
                continue

            # Check if word ends with this pattern (removing leading dash)
            pattern = family_pattern.lstrip("-")
            if word.endswith(pattern) and len(word) > len(pattern):
                families.append(("word_family", family_pattern))

        return families

    def _detect_morphemes(self, word: str) -> List[Tuple[str, str]]:
        """Detect prefixes and suffixes in a word."""
        morphemes: List[Tuple[str, str]] = []

        if "prefixes" in MORPHEMES:
            for prefix in MORPHEMES["prefixes"].keys():
                prefix_clean = prefix.rstrip("-")
                if word.startswith(prefix_clean) and len(word) > len(prefix_clean) + 2:
                    morphemes.append(("morpheme_prefix", prefix))

        if "suffixes" in MORPHEMES:
            for suffix in MORPHEMES["suffixes"].keys():
                suffix_clean = suffix.lstrip("-")
                if word.endswith(suffix_clean) and len(word) > len(suffix_clean) + 2:
                    morphemes.append(("morpheme_suffix", suffix))

        return morphemes

    def get_mastery_summary(self) -> str:
        """Generate a summary of concept mastery for the LLM prompt."""
        if not self.concepts:
            return ""

        lines = ["CONCEPT MASTERY:"]

        mastered = []
        learning = []
        needs_practice = []

        for key, mastery in self.concepts.items():
            level = mastery.mastery_level
            display = f"{mastery.concept_id} ({mastery.success_ratio:.0%})"
            if level == "mastered":
                mastered.append(display)
            elif level == "learning":
                learning.append(display)
            elif level == "needs_practice":
                needs_practice.append(display)

        if mastered:
            lines.append(f"- Mastered: {', '.join(mastered[:5])}")
        if learning:
            lines.append(f"- Learning: {', '.join(learning[:5])}")
        if needs_practice:
            lines.append(f"- Needs practice: {', '.join(needs_practice[:5])}")

        if len(lines) == 1:
            return ""

        lines.append("")
        lines.append("TEACHING ADVICE: Build on 'learning' concepts to boost confidence!")

        return "\n".join(lines)

    def suggest_intervention_type(self, word: str) -> Optional[str]:
        """Suggest the best intervention type based on word characteristics and child's mastery.

        Returns a tool name or None if no specific suggestion.
        """
        concepts = self.detect_concepts_in_word(word)

        if not concepts:
            return None

        # Check if any concept is in "learning" state - great opportunity to reinforce!
        for concept_type, concept_id in concepts:
            key = f"{concept_type}:{concept_id}"
            if key in self.concepts:
                mastery = self.concepts[key]
                if mastery.mastery_level == "learning":
                    # This is a concept they're actively learning
                    if concept_type == "phonics_rule":
                        return "prompt_decoding_strategy"
                    elif concept_type == "word_family":
                        return "teach_by_analogy"
                    elif concept_type.startswith("morpheme"):
                        return "routine_morpheme_breakdown"

        # Check for teachable patterns the child hasn't seen yet
        for concept_type, concept_id in concepts:
            key = f"{concept_type}:{concept_id}"
            if key not in self.concepts or self.concepts[key].times_taught == 0:
                # New concept - great teaching opportunity!
                if concept_type == "phonics_rule":
                    return "prompt_decoding_strategy"
                elif concept_type == "word_family":
                    return "teach_word_family"
                elif concept_type.startswith("morpheme"):
                    return "routine_morpheme_breakdown"

        return None

    def get_analogy_suggestion(self, word: str) -> Optional[Dict[str, str]]:
        """Suggest a known word for analogy-based teaching.

        Returns dict with 'known_word' and 'pattern' if found.
        """
        _ensure_knowledge_loaded()
        word_lower = word.lower()

        # Find word families this word belongs to
        for family_pattern, family_words in WORD_FAMILIES.items():
            if family_pattern.startswith("_"):
                continue

            pattern = family_pattern.lstrip("-")
            if word_lower.endswith(pattern) and word_lower in family_words:
                # Find a simpler word from the same family
                for candidate in family_words:
                    if candidate != word_lower and len(candidate) <= len(word_lower):
                        # Check if child has seen this word successfully
                        key = f"word_family:{family_pattern}"
                        if key in self.concepts:
                            mastery = self.concepts[key]
                            if candidate in mastery.words_practiced:
                                return {
                                    "known_word": candidate,
                                    "pattern": family_pattern,
                                }
                        # Or just suggest a simple word
                        if len(candidate) <= 4:
                            return {
                                "known_word": candidate,
                                "pattern": family_pattern,
                            }

        return None

    def get_morpheme_breakdown(self, word: str) -> Optional[Dict[str, Any]]:
        """Get morpheme breakdown information for a word.

        Returns dict with prefix/root/suffix info if applicable.
        """
        _ensure_knowledge_loaded()
        word_lower = word.lower()

        result = {"word": word, "root": word_lower}

        # Check prefixes
        if "prefixes" in MORPHEMES:
            for prefix, info in MORPHEMES["prefixes"].items():
                prefix_clean = prefix.rstrip("-")
                if word_lower.startswith(prefix_clean) and len(word_lower) > len(prefix_clean) + 2:
                    result["prefix"] = prefix_clean
                    result["prefix_meaning"] = info.get("kid_friendly", info.get("meaning", ""))
                    result["root"] = word_lower[len(prefix_clean):]
                    break

        # Check suffixes (on the root, after prefix removal)
        root = result.get("root", word_lower)
        if "suffixes" in MORPHEMES:
            for suffix, info in MORPHEMES["suffixes"].items():
                suffix_clean = suffix.lstrip("-")
                if root.endswith(suffix_clean) and len(root) > len(suffix_clean) + 2:
                    result["suffix"] = suffix_clean
                    result["suffix_meaning"] = info.get("kid_friendly", info.get("meaning", ""))
                    result["root"] = root[:-len(suffix_clean)]
                    break

        # Only return if we found something useful
        if "prefix" in result or "suffix" in result:
            return result

        return None

    def get_phonics_rule_info(self, word: str) -> Optional[Dict[str, Any]]:
        """Get phonics rule information for teaching a word.

        Returns dict with rule details if a teachable pattern is found.
        """
        _ensure_knowledge_loaded()
        word_lower = word.lower()

        # Check for silent E
        if len(word_lower) >= 4 and word_lower[-1] == "e" and word_lower[-2] not in "aeiou":
            vowel_pos = None
            for i in range(len(word_lower) - 2):
                if word_lower[i] in "aeiou":
                    vowel_pos = i
                    break
            if vowel_pos is not None:
                vowel = word_lower[vowel_pos]
                return {
                    "strategy": "silent_e",
                    "pattern_highlight": f"{vowel}_e",
                    "explanation": PHONICS_RULES.get("silent_e", {}).get(
                        "kid_friendly",
                        "The E at the end is quiet, but it makes the other vowel say its name!"
                    ),
                }

        # Check vowel teams
        vowel_teams = {
            "ai": "vowel_team_ai_ay",
            "ay": "vowel_team_ai_ay",
            "ea": "vowel_team_ea_ee",
            "ee": "vowel_team_ea_ee",
            "oa": "vowel_team_oa_ow",
            "ow": "vowel_team_oa_ow",
            "oo": "vowel_team_oo",
            "ou": "vowel_team_ou_ow",
        }
        for vt, rule_key in vowel_teams.items():
            if vt in word_lower:
                rule_info = PHONICS_RULES.get(rule_key, {})
                return {
                    "strategy": "vowel_team",
                    "pattern_highlight": vt,
                    "explanation": rule_info.get(
                        "kid_friendly",
                        "When two vowels go walking, the first one does the talking!"
                    ),
                }

        # Check R-controlled vowels
        r_controlled = ["ar", "er", "ir", "or", "ur"]
        for rc in r_controlled:
            if rc in word_lower:
                rule_key = f"r_controlled_{rc}" if rc == "ar" or rc == "or" else "r_controlled_er_ir_ur"
                rule_info = PHONICS_RULES.get(rule_key, {})
                return {
                    "strategy": "r_controlled",
                    "pattern_highlight": rc,
                    "explanation": rule_info.get(
                        "kid_friendly",
                        "R is bossy! It changes how the vowel sounds!"
                    ),
                }

        # Check digraphs
        digraphs = {
            "sh": "consonant_digraph_sh",
            "ch": "consonant_digraph_ch",
            "th": "consonant_digraph_th",
            "wh": "consonant_digraph_wh",
            "ck": "consonant_digraph_ck",
            "ng": "consonant_digraph_ng",
        }
        for dg, rule_key in digraphs.items():
            if dg in word_lower:
                rule_info = PHONICS_RULES.get(rule_key, {})
                return {
                    "strategy": "digraph",
                    "pattern_highlight": dg,
                    "explanation": rule_info.get(
                        "kid_friendly",
                        "These two letters work together to make ONE special sound!"
                    ),
                }

        return None

    def to_dict(self) -> Dict[str, Any]:
        """Convert tracker state to dictionary for serialization."""
        return {
            "concepts": {k: v.to_dict() for k, v in self.concepts.items()},
            "summary": self.get_mastery_summary(),
        }


# Module-level convenience functions
def detect_word_concepts(word: str) -> List[Tuple[str, str]]:
    """Detect concepts in a word without tracking."""
    _ensure_knowledge_loaded()
    tracker = ConceptTracker()
    return tracker.detect_concepts_in_word(word)


def get_teaching_suggestion(word: str) -> Dict[str, Any]:
    """Get teaching suggestions for a word.

    Returns dict with:
    - suggested_tool: Best tool to use
    - analogy: Optional analogy suggestion
    - morphemes: Optional morpheme breakdown
    - phonics_rule: Optional phonics rule info
    """
    _ensure_knowledge_loaded()
    tracker = ConceptTracker()

    result = {
        "word": word,
        "concepts": tracker.detect_concepts_in_word(word),
    }

    # Get specific suggestions
    analogy = tracker.get_analogy_suggestion(word)
    if analogy:
        result["analogy"] = analogy

    morphemes = tracker.get_morpheme_breakdown(word)
    if morphemes:
        result["morphemes"] = morphemes

    phonics = tracker.get_phonics_rule_info(word)
    if phonics:
        result["phonics_rule"] = phonics

    # Determine best suggested tool
    if phonics:
        result["suggested_tool"] = "prompt_decoding_strategy"
    elif analogy:
        result["suggested_tool"] = "teach_by_analogy"
    elif morphemes:
        result["suggested_tool"] = "routine_morpheme_breakdown"
    else:
        result["suggested_tool"] = None

    return result


__all__ = [
    "ConceptMastery",
    "ConceptTracker",
    "detect_word_concepts",
    "get_teaching_suggestion",
    "WORD_FAMILIES",
    "MORPHEMES",
    "PHONICS_RULES",
]
