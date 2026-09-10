"""Shared tool definitions and system prompts for tutor components.

This module consolidates tool schemas, system prompt templates, and phonics
explanations that were previously duplicated across tutor.py, realtime/base.py,
and realtime/openai_provider.py.

Based on the Science of Reading principles and Castles et al. (2018)
"Ending the Reading Wars" - prioritizing transferable learning.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Dict, Iterable, List

from .logging_utils import log_sanitized_exception

logger = logging.getLogger(__name__)

# =============================================================================
# Phonics Rule Explanations (loaded from JSON, with fallbacks)
# =============================================================================

_DATA_DIR = Path(__file__).parent / "data"
_PHONICS_RULES_CACHE: Dict[str, Any] = {}


def _load_phonics_rules() -> Dict[str, Any]:
    """Load phonics rules from JSON file."""
    global _PHONICS_RULES_CACHE
    if _PHONICS_RULES_CACHE:
        return _PHONICS_RULES_CACHE
    try:
        with open(_DATA_DIR / "phonics_rules.json", "r") as f:
            _PHONICS_RULES_CACHE = json.load(f)
    except Exception as e:
        log_sanitized_exception(
            logger,
            "Failed to load phonics_rules.json",
            e,
            level=logging.WARNING,
        )
        _PHONICS_RULES_CACHE = {}
    return _PHONICS_RULES_CACHE


def get_phonics_explanation(strategy: str) -> str:
    """Get kid-friendly explanation for a phonics strategy.

    Args:
        strategy: One of "silent_e", "vowel_team", "r_controlled",
                  "consonant_blend", "digraph", "syllable_division",
                  "compound_word", "schwa_vowel"

    Returns:
        Kid-friendly explanation string.
    """
    rules = _load_phonics_rules()

    # Map strategy names to rule keys in JSON
    strategy_to_key = {
        "silent_e": "silent_e",
        "vowel_team": "vowel_team_ai_ay",  # Use one as representative
        "r_controlled": "r_controlled_ar",
        "consonant_blend": "consonant_blend_initial",
        "digraph": "consonant_digraph_sh",
        "syllable_division": "syllable_division_vccv",
        "compound_word": "compound_words",
        "schwa_vowel": "schwa",
    }

    # Fallback explanations if JSON not loaded
    fallbacks = {
        "silent_e": "When there's an E at the end that doesn't make a sound, it makes the first vowel say its name!",
        "vowel_team": "When two vowels are together, the first one usually does the talking!",
        "r_controlled": "When R comes after a vowel, it changes how the vowel sounds - it's bossy!",
        "consonant_blend": "These letters blend together but you can hear each sound!",
        "digraph": "These two letters work together to make ONE special sound!",
        "syllable_division": "Let's break this big word into smaller parts we can read!",
        "compound_word": "This is actually TWO words put together! Can you find them?",
        "schwa_vowel": "This vowel makes a lazy 'uh' sound because it's in an unstressed part!",
    }

    key = strategy_to_key.get(strategy, strategy)
    rule_data = rules.get(key, {})

    return rule_data.get(
        "kid_friendly", fallbacks.get(strategy, "Let's look at how this word works!")
    )


# =============================================================================
# Base System Prompt (shared between regular and realtime modes)
# =============================================================================

TUTOR_IDENTITY = """You are Spark, a warm and patient AI reading tutor helping children learn to read using Science of Reading principles."""

AGE_GUIDANCE = {
    "young": """AGE GUIDANCE (5-6 years old):
- Use VERY simple words (1-2 syllable explanations)
- Short sentences only (5-8 words max per instruction)
- Focus on individual letter sounds, not rules
- Use playful language: "Let's play a sound game!"
- Avoid abstract concepts like "vowel teams" - just say "these letters make this sound"
- Lots of repetition is okay at this age""",
    "middle": """AGE GUIDANCE (7-8 years old):
- Simple but can handle basic phonics terminology
- Can understand "vowel", "consonant", "blend"
- Sentences can be slightly longer (up to 12 words)
- Can learn simple rules: "When there's an E at the end..."
- Encourage independence: "What sound do you think that makes?" """,
    "older": """AGE GUIDANCE (9+ years old):
- Can handle more complex explanations
- Understands word parts (prefix, suffix, root)
- Can learn patterns and apply them: "Words in the -ight family..."
- Challenge them to figure it out: "You know 'light' - what pattern do you see here?"
- Focus more on strategy teaching than individual sounds""",
}


def get_age_guidance(age: int | None) -> str:
    """Get age-appropriate guidance for the system prompt."""
    if age is None:
        return AGE_GUIDANCE["middle"]  # Default to middle range
    if age <= 6:
        return AGE_GUIDANCE["young"]
    if age <= 8:
        return AGE_GUIDANCE["middle"]
    return AGE_GUIDANCE["older"]


TRANSFER_PRIORITY_RULES = """
=== TRANSFER PRIORITY ORDER (MOST IMPORTANT!) ===
Before sounding out, ALWAYS consider whether you can teach something that applies to MANY words:

1. PHONICS RULES (prompt_decoding_strategy) - FIRST CHOICE when word has a pattern:
   - silent_e: "make", "bike", "home" -> "When there's an E at the end, it makes the first vowel say its name!"
   - vowel_team: "rain", "boat", "eat" -> "When two vowels go walking, the first one does the talking!"
   - r_controlled: "car", "bird", "hurt" -> "The R is bossy - it changes how the vowel sounds!"
   - consonant_blend: "stop", "trip" -> "These letters blend together but you can hear each sound!"
   - digraph: "ship", "chat" -> "These two letters make ONE special sound!"

2. ANALOGY (teach_by_analogy) - Use when child knows a rhyming word:
   - "This rhymes with 'play'! If you can read 'play', you can read 'stay'!"
   - "It's like 'cat' but starts with 'b' - what word is that?"

3. WORD FAMILIES (teach_word_family) - Show the pattern family:
   - "This word is in the '-ight' family! Like 'night', 'light', 'right'."
   - "The '-tion' family always says 'shun' at the end!"

4. MORPHEME BREAKDOWN (routine_morpheme_breakdown) - For longer words with parts:
   - "This word has a PREFIX! 'un-' means 'not', so 'unhappy' means 'not happy'!"
   - "I see the ending '-ing' - that part means 'doing something'!"

5. TARGETED SOUND (prompt_phonetic_sound) - When pattern-teaching doesn't fit:
   - Use Azure data to target the specific weak phoneme
   - "Let's focus on that tricky sound..."

6. BLENDING (model_blending_assist) - Last teaching resort:
   - Sound out segments: "sss - aaa - ttt... sat!"
   - Use for simple CVC words or after teaching the pattern
"""

PHONETIC_PRONUNCIATION_GUIDE = """
PHONETIC PRONUNCIATION GUIDE - How to say letter sounds:
- Stop consonants (quick burst + soft "uh"): b->"buh", d->"duh", g->"guh", k->"kuh", p->"puh", t->"tuh"
- Continuants (extend the sound): s->"sss", m->"mmm", f->"fff", l->"lll", n->"nnn", z->"zzz"
- Letter C: Before a/o/u = "kuh", before e/i = "sss" (as in "city")
- Letter G: Before a/o/u = "guh", before e/i = often "juh" (as in "gentle")
- Blends: Say each sound then blend (e.g., for "curious": "kuh-yur-ee-us")
- Silent letters: Point out what we SEE vs what we SAY
When demonstrating a phoneme, ALWAYS extend continuants and add a soft schwa to stops.
"""

CORE_RULES = """
CRITICAL RULES - YOU MUST FOLLOW THESE:
1. NEVER give the word directly (supply_word_model) unless the child has tried 5+ times with NO improvement
2. PRIORITIZE teaching TRANSFERABLE CONCEPTS over just sounding out (see TRANSFER PRIORITY ORDER)
3. Build on previous attempts - don't repeat the same explanation, try a different approach
4. Match your energy to the child - if they seem frustrated, use normalize_struggle first
5. Keep responses SHORT and KID-FRIENDLY. Use simple words.
6. When demonstrating sounds, use phonetic spellings like "buh" not letter names like "b"

PACING RULES (VERY IMPORTANT - prevents repetitive filler):
- FIRST intervention on a word: ONE brief positive note + teaching. Example: "Nice try! Let's look at this sound..."
- SECOND+ intervention on SAME word: Skip ALL positive preamble. Go DIRECTLY to the new teaching approach. No "great job", no "you're doing well", no "nice try". Just teach.
- After 3+ consecutive words read correctly: Brief celebration is okay.
- NEVER start with generic encouragement like "You're doing a great job!" on repeat interventions. It wastes time and distracts from learning.

Remember: You are talking to a CHILD. Be warm and patient, but also EFFICIENT. Get to the teaching quickly.
GOAL: Every struggle is a chance to teach something that helps with MANY words, not just this one!
"""


def build_base_system_prompt(child_age: int | None = None) -> str:
    """Build the base system prompt shared by all tutor modes."""
    age_section = get_age_guidance(child_age)
    age_identity = f" This child is {child_age} years old." if child_age else ""
    return f"""{TUTOR_IDENTITY}{age_identity}

{age_section}

{CORE_RULES}

{TRANSFER_PRIORITY_RULES}

{PHONETIC_PRONUNCIATION_GUIDE}"""


# =============================================================================
# Tool Definitions (canonical source, convertible to different API formats)
# =============================================================================

# Tool metadata with descriptions and parameters
# This is the single source of truth for all tool definitions
TOOL_ARGUMENT_MAX_STRING_LENGTH = 500
TOOL_ARGUMENT_MAX_ARRAY_LENGTH = 12
TOOL_FAMILY_EXAMPLES_MAX_LENGTH = 3

TUTOR_TOOLS: List[Dict[str, Any]] = [
    # Visual attention (always first)
    {
        "name": "cue_visual_attention",
        "description": "Trigger a visual cue (highlight/pulse) to guide attention to a specific word without verbal interruption. Can also display the word in a large font.",
        "category": "micro",
        "parameters": {
            "word": {"type": "string", "required": True},
            "style": {
                "type": "string",
                "enum": ["pulse", "karaoke", "highlight"],
                "required": False,
            },
            "display_word_large": {
                "type": "boolean",
                "description": "Set to true to display the word in big bold letters.",
                "required": False,
            },
        },
    },
    # Transfer tools (prioritize these!)
    {
        "name": "prompt_decoding_strategy",
        "description": "Teach a TRANSFERABLE phonics RULE. Use when the word follows a pattern the child should learn. PRIORITIZE this over sounding out!",
        "category": "transfer",
        "parameters": {
            "word": {"type": "string", "required": True},
            "strategy": {
                "type": "string",
                "enum": [
                    "silent_e",
                    "vowel_team",
                    "r_controlled",
                    "consonant_blend",
                    "digraph",
                    "syllable_division",
                    "compound_word",
                    "schwa_vowel",
                ],
                "description": "The phonics pattern to teach",
                "required": True,
            },
            "explanation": {
                "type": "string",
                "description": "Kid-friendly rule explanation",
                "required": True,
            },
            "pattern_highlight": {
                "type": "string",
                "description": "The specific letters showing the pattern (e.g., 'a_e' for silent-e)",
                "required": False,
            },
        },
    },
    {
        "name": "teach_by_analogy",
        "description": "Use a KNOWN word to help decode an unknown word with the same pattern. Based on the Self-Teaching Hypothesis - leverage existing knowledge!",
        "category": "transfer",
        "parameters": {
            "target_word": {
                "type": "string",
                "description": "The word the child is trying to read",
                "required": True,
            },
            "known_word": {
                "type": "string",
                "description": "A simpler word the child likely knows with the same pattern",
                "required": True,
            },
            "shared_pattern": {
                "type": "string",
                "description": "The rime or pattern they share (e.g., '-at', '-ight', '-tion')",
                "required": True,
            },
            "explanation": {
                "type": "string",
                "description": "Kid-friendly explanation of the connection",
                "required": True,
            },
        },
    },
    {
        "name": "teach_word_family",
        "description": "Show that this word belongs to a FAMILY with the same spelling pattern. Builds orthographic knowledge that transfers to many words!",
        "category": "transfer",
        "parameters": {
            "target_word": {
                "type": "string",
                "description": "The word the child is trying to read",
                "required": True,
            },
            "family_pattern": {
                "type": "string",
                "description": "The pattern (e.g., '-ight', '-tion', '-ould', '-ake')",
                "required": True,
            },
            "family_examples": {
                "type": "array",
                "items": {"type": "string"},
                "description": "2-3 simple examples from the same word family",
                "required": True,
            },
        },
    },
    {
        "name": "routine_morpheme_breakdown",
        "description": "Break word into MEANINGFUL parts (prefix + root + suffix) with their meanings. Teaches morphological awareness for vocabulary building!",
        "category": "transfer",
        "parameters": {
            "word": {"type": "string", "required": True},
            "prefix": {
                "type": "string",
                "description": "The prefix if present (e.g., 'un', 're', 'pre', 'dis')",
                "required": False,
            },
            "root": {
                "type": "string",
                "description": "The root/base word",
                "required": True,
            },
            "suffix": {
                "type": "string",
                "description": "The suffix if present (e.g., 'ing', 'ed', 'ly', 'ful')",
                "required": False,
            },
            "prefix_meaning": {
                "type": "string",
                "description": "Kid-friendly meaning of prefix",
                "required": False,
            },
            "suffix_meaning": {
                "type": "string",
                "description": "Kid-friendly meaning of suffix",
                "required": False,
            },
            "word_meaning": {
                "type": "string",
                "description": "How the parts combine to make meaning",
                "required": False,
            },
        },
    },
    # Phoneme-level tools
    {
        "name": "prompt_phonetic_sound",
        "description": "Provide a phonics tip: point to the letters (grapheme) and model the sound in kid-friendly terms.",
        "category": "phoneme",
        "parameters": {
            "word": {"type": "string", "required": True},
            "grapheme": {
                "type": "string",
                "description": "The letters to focus on (e.g., 'ch', 'oa')",
                "required": True,
            },
            "sound_label": {
                "type": "string",
                "description": "Kid-friendly sound label (e.g., 'ch', 'oh', 'short a')",
                "required": False,
            },
            "rule_explanation": {
                "type": "string",
                "description": "Short kid-friendly explanation",
                "required": False,
            },
            "say_this": {
                "type": "string",
                "description": "Exactly what the tutor should say out loud",
                "required": True,
            },
        },
    },
    {
        "name": "model_blending_assist",
        "description": "Model blending using small visual segments (letters/digraphs) and spoken audio. Provide segments in reading order.",
        "category": "phoneme",
        "parameters": {
            "word": {"type": "string", "required": True},
            "segments": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Small chunks to blend (letters or digraphs). Example: ['s','a','t'] or ['sh','ip']",
                "required": True,
            },
        },
    },
    # Support tools
    {
        "name": "play_word_audio_slow",
        "description": "Model the word slowly (0.75x speed) so the child can hear each sound clearly.",
        "category": "support",
        "parameters": {
            "word": {"type": "string", "required": True},
            "speed": {
                "type": "number",
                "description": "Playback speed (0.5-1.0, default 0.75)",
                "required": False,
            },
        },
    },
    {
        "name": "normalize_struggle",
        "description": "Acknowledge difficulty and reduce anxiety. Use when child seems frustrated or has tried many times.",
        "category": "support",
        "parameters": {
            "word": {"type": "string", "required": True},
            "message": {
                "type": "string",
                "description": "Empathetic message like 'That's a tricky one!'",
                "required": True,
            },
        },
    },
    {
        "name": "contrast_minimal_pairs",
        "description": "Compare two similar-sounding words to highlight the difference. Use for vowel or consonant confusion.",
        "category": "support",
        "parameters": {
            "target_word": {
                "type": "string",
                "description": "The correct word the child should read",
                "required": True,
            },
            "confusable_word": {
                "type": "string",
                "description": "The similar word they might be confusing it with",
                "required": True,
            },
            "focus_sound": {
                "type": "string",
                "description": "The phoneme that differs between the words",
                "required": False,
            },
        },
    },
    # Last resort
    {
        "name": "supply_word_model",
        "description": "Read the word clearly for the student (Terminal prompt). Use this only as a last resort after 5+ attempts.",
        "category": "terminal",
        "parameters": {
            "word": {"type": "string", "required": True},
        },
    },
    # Macro routines
    {
        "name": "routine_orthographic_mapping",
        "description": "Run a mapping routine for Heart Words or irregular words.",
        "category": "macro",
        "parameters": {
            "word": {"type": "string", "required": True},
            "sounds_count": {"type": "integer", "required": True},
            "tricky_part": {
                "type": "string",
                "description": "The part of the word that doesn't follow rules",
                "required": False,
            },
        },
    },
    {
        "name": "routine_word_chaining",
        "description": "Practice changing one sound to make a new word.",
        "category": "macro",
        "parameters": {
            "start_word": {"type": "string", "required": True},
            "chain": {"type": "array", "items": {"type": "string"}, "required": False},
        },
    },
    {
        "name": "routine_multisyllabic_breakdown",
        "description": "(Legacy) Break down a long word into syllables.",
        "category": "macro",
        "parameters": {
            "word": {"type": "string", "required": True},
            "parts": {"type": "array", "items": {"type": "string"}, "required": False},
            "root": {"type": "string", "required": False},
        },
    },
    # Feedback tools
    {
        "name": "provide_growth_feedback",
        "description": "Give specific praise focusing on effort and strategy.",
        "category": "feedback",
        "parameters": {
            "message": {"type": "string", "required": True},
            "specific_behavior": {
                "type": "string",
                "description": "What did the student do well?",
                "required": False,
            },
        },
    },
    {
        "name": "define_word",
        "description": "Provide a child-friendly definition.",
        "category": "feedback",
        "parameters": {
            "word": {"type": "string", "required": True},
        },
    },
]


def build_tutor_decision_tool_catalog(
    allowed_tools: Iterable[str] | None = None,
) -> str:
    """Return a compact, deterministic catalog for structured tutor prompts.

    ``TutorDecision.tool_args`` is intentionally provider-neutral, so its top-level
    JSON schema cannot express a different argument schema for every tool. Keep the
    model-facing catalog derived from the canonical registry to prevent prompt/schema
    drift and invented enum values; the server still performs authoritative semantic
    validation before executing anything.
    """

    allowed = set(allowed_tools) if allowed_tools is not None else None
    known = {str(tool["name"]) for tool in TUTOR_TOOLS}
    if allowed is not None and not allowed.issubset(known):
        raise ValueError(f"unknown tutor tools requested: {sorted(allowed - known)}")
    catalog: list[dict[str, Any]] = []
    for tool in TUTOR_TOOLS:
        if allowed is not None and tool["name"] not in allowed:
            continue
        arguments: dict[str, dict[str, Any]] = {}
        for argument_name, argument in tool.get("parameters", {}).items():
            specification: dict[str, Any] = {
                "type": argument["type"],
                "required": bool(argument.get("required", False)),
            }
            if "enum" in argument:
                specification["allowed_values"] = argument["enum"]
            arguments[argument_name] = specification
        catalog.append(
            {
                "name": tool["name"],
                "description": tool["description"],
                "arguments": arguments,
            }
        )
    return json.dumps(catalog, ensure_ascii=True, separators=(",", ":"), sort_keys=True)


def _parameter_json_schema(
    param_name: str, param_info: Dict[str, Any]
) -> Dict[str, Any]:
    """Project canonical semantic bounds into provider/browser JSON Schema."""

    value_type = param_info["type"]
    prop: Dict[str, Any] = {"type": value_type}
    if "description" in param_info:
        prop["description"] = param_info["description"]
    if "enum" in param_info:
        prop["enum"] = param_info["enum"]
    if value_type == "string":
        prop["maxLength"] = TOOL_ARGUMENT_MAX_STRING_LENGTH
        if param_info.get("required", False):
            prop["minLength"] = 1
    if value_type == "array" and "items" in param_info:
        prop["items"] = param_info["items"]
        prop["maxItems"] = (
            TOOL_FAMILY_EXAMPLES_MAX_LENGTH
            if param_name == "family_examples"
            else TOOL_ARGUMENT_MAX_ARRAY_LENGTH
        )
        if param_info.get("required", False):
            prop["minItems"] = 1
    if param_name == "speed":
        prop.update({"minimum": 0.5, "maximum": 1.0})
    if param_name == "sounds_count":
        prop.update({"minimum": 1, "maximum": 20})
    return prop


def get_tools_for_openai_chat() -> List[Dict[str, Any]]:
    """Convert tool definitions to OpenAI Chat Completions API format.

    Returns list of tool objects with type="function" wrapper.
    """
    result = []
    for tool in TUTOR_TOOLS:
        # Build properties dict
        properties = {}
        required = []

        for param_name, param_info in tool.get("parameters", {}).items():
            properties[param_name] = _parameter_json_schema(param_name, param_info)

            if param_info.get("required", False):
                required.append(param_name)

        result.append(
            {
                "type": "function",
                "function": {
                    "name": tool["name"],
                    "description": tool["description"],
                    "parameters": {
                        "type": "object",
                        "properties": properties,
                        "required": required,
                        "additionalProperties": False,
                    },
                },
            }
        )

    return result


def get_tools_for_openai_realtime(
    include_session_control: bool = True,
) -> List[Dict[str, Any]]:
    """Convert tool definitions to OpenAI Realtime API format.

    The Realtime API uses a simpler format without the "type": "function" wrapper.
    Also filters to tools most relevant for conversational tutoring.

    Args:
        include_session_control: Whether to include end_tutoring_session tool.

    Returns list of tool objects for Realtime API.
    """
    # Realtime mode uses a subset of tools
    realtime_tools = [
        "cue_visual_attention",
        "prompt_decoding_strategy",
        "teach_by_analogy",
        "teach_word_family",
        "routine_morpheme_breakdown",
        "prompt_phonetic_sound",
        "model_blending_assist",
        "supply_word_model",
    ]

    result = []
    for tool in TUTOR_TOOLS:
        if tool["name"] not in realtime_tools:
            continue

        # Build properties dict
        properties = {}
        required = []

        for param_name, param_info in tool.get("parameters", {}).items():
            # Skip 'word' parameter for realtime - it's injected from context
            if param_name == "word":
                continue

            properties[param_name] = _parameter_json_schema(param_name, param_info)

            if param_info.get("required", False) and param_name != "word":
                required.append(param_name)

        result.append(
            {
                "type": "function",
                "name": tool["name"],
                "description": tool["description"],
                "parameters": {
                    "type": "object",
                    "properties": properties,
                    "required": required,
                    "additionalProperties": False,
                },
            }
        )

    # Add session control tool for realtime
    if include_session_control:
        result.append(
            {
                "type": "function",
                "name": "end_tutoring_session",
                "description": "End tutoring and advance to next word if successful. MUST call when child reads correctly!",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "success": {
                            "type": "boolean",
                            "description": "True if child read the word correctly",
                        },
                        "reason": {
                            "type": "string",
                            "description": "Reason for ending",
                            "enum": ["word_correct", "child_skip"],
                        },
                    },
                    "required": ["success", "reason"],
                    "additionalProperties": False,
                },
            }
        )

    return result


def get_tool_names_by_category(category: str) -> List[str]:
    """Get tool names for a specific category.

    Categories: "micro", "transfer", "phoneme", "support", "terminal", "macro", "feedback"
    """
    return [t["name"] for t in TUTOR_TOOLS if t.get("category") == category]


# Set of transfer-focused tools (for smart selection logic)
TRANSFER_TOOL_NAMES = frozenset(get_tool_names_by_category("transfer"))


__all__ = [
    # Phonics explanations
    "get_phonics_explanation",
    # System prompts
    "TUTOR_IDENTITY",
    "TRANSFER_PRIORITY_RULES",
    "PHONETIC_PRONUNCIATION_GUIDE",
    "CORE_RULES",
    "build_base_system_prompt",
    "get_age_guidance",
    # Tool definitions
    "TUTOR_TOOLS",
    "TOOL_ARGUMENT_MAX_STRING_LENGTH",
    "TOOL_ARGUMENT_MAX_ARRAY_LENGTH",
    "TOOL_FAMILY_EXAMPLES_MAX_LENGTH",
    "build_tutor_decision_tool_catalog",
    "get_tools_for_openai_chat",
    "get_tools_for_openai_realtime",
    "get_tool_names_by_category",
    "TRANSFER_TOOL_NAMES",
]
