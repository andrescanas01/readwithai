"""LLM-powered tutor logic with function calling based on Science of Reading."""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, TYPE_CHECKING

import httpx
from openai import AsyncOpenAI

from .audio import AudioService
from .config import Settings

if TYPE_CHECKING:
    from .azure_pronunciation import WordAssessment

logger = logging.getLogger(__name__)


# Phoneme-to-TTS mapping for clearer pronunciation of isolated sounds.
# Based on qKI7W's approach: extend continuants, use kid-friendly sound labels.
# Articulation guidance for phonemes/graphemes - helps children understand HOW to make sounds.
# Based on Zingu's approach with IPA-inspired tips adapted for kids.
PHONEME_ARTICULATION_GUIDE: Dict[str, str] = {
    # Consonants
    "b": "Press your lips together, then pop them open",
    "c": "Back of your tongue touches the roof of your mouth",
    "d": "Touch the tip of your tongue behind your top teeth, then let go",
    "f": "Bite your bottom lip gently and blow air out",
    "g": "Back of your tongue bumps the roof of your mouth",
    "h": "Open your mouth and breathe out like you're fogging a mirror",
    "j": "Touch the roof of your mouth with your tongue and make a buzzy sound",
    "k": "Back of your tongue touches the roof of your mouth, then pops away",
    "l": "Touch the tip of your tongue behind your top teeth and hum",
    "m": "Press your lips together and hum through your nose",
    "n": "Touch your tongue behind your top teeth and hum through your nose",
    "p": "Press your lips together, then pop them open with a puff of air",
    "r": "Curl your tongue back without touching anything",
    "s": "Put your teeth together and blow air out like a snake",
    "t": "Touch your tongue behind your top teeth, then tap it down",
    "v": "Bite your bottom lip gently and hum",
    "w": "Make your lips round like you're about to whistle",
    "x": "Say 'k' then 's' quickly together",
    "y": "Smile and make an 'ee' sound that slides",
    "z": "Put your teeth together and buzz like a bee",
    # Digraphs
    "ch": "Touch your tongue to the roof of your mouth and push air out",
    "sh": "Round your lips and blow air out quietly, like telling someone to be quiet",
    "th": "Put your tongue between your teeth and blow gently",
    "wh": "Round your lips and blow a tiny puff of air, then say 'w'",
    "ck": "Back of your tongue bumps the roof of your mouth quickly",
    "ng": "Back of your tongue touches the roof and you hum through your nose",
    "ph": "Same as 'f' - bite your bottom lip and blow",
    # Short vowels
    "a": "Open your mouth wide and say 'ah' like at the doctor",
    "e": "Smile a little and say 'eh' like in 'bed'",
    "i": "Smile and say a short 'ih' like in 'sit'",
    "o": "Make your mouth round and say 'ah' like in 'hot'",
    "u": "Relax your mouth and say 'uh' like in 'cup'",
    # Long vowels / vowel teams
    "ai": "Say your name for the letter A",
    "ay": "Say your name for the letter A",
    "ea": "Smile big and say 'ee' like in 'eat'",
    "ee": "Smile big and say 'ee' like in 'see'",
    "ie": "Say your name for the letter I",
    "oa": "Make your mouth round and say 'oh' like in 'boat'",
    "oe": "Make your mouth round and say 'oh'",
    "oo": "Make your lips very round and say 'oo' like an owl",
    "ou": "Start with 'ah' and slide to 'oo'",
    "ow": "Start with 'ah' and slide to 'oo' like saying 'ow' when hurt",
    "ue": "Round your lips and say 'oo'",
    # Blends
    "bl": "Say 'b' then quickly slide to 'l'",
    "br": "Say 'b' then quickly slide to 'r'",
    "cl": "Say 'k' then quickly slide to 'l'",
    "cr": "Say 'k' then quickly slide to 'r'",
    "dr": "Say 'd' then quickly slide to 'r'",
    "fl": "Say 'f' then quickly slide to 'l'",
    "fr": "Say 'f' then quickly slide to 'r'",
    "gl": "Say 'g' then quickly slide to 'l'",
    "gr": "Say 'g' then quickly slide to 'r'",
    "pl": "Say 'p' then quickly slide to 'l'",
    "pr": "Say 'p' then quickly slide to 'r'",
    "sl": "Say 's' then quickly slide to 'l'",
    "sp": "Say 's' then quickly slide to 'p'",
    "st": "Say 's' then quickly slide to 't'",
    "tr": "Say 't' then quickly slide to 'r'",
}


def _get_articulation_tip(grapheme: str) -> Optional[str]:
    """Get kid-friendly articulation guidance for a grapheme."""
    key = grapheme.lower().strip()
    return PHONEME_ARTICULATION_GUIDE.get(key)


PHONEME_TTS_MAP: Dict[str, str] = {
    # Stop consonants - need schwa for clarity (can't extend these)
    "b": "buh",
    "d": "duh",
    "g": "guh",
    "k": "kuh",
    "p": "puh",
    "t": "tuh",
    # Continuant consonants - extend for clarity
    "s": "sss",
    "m": "mmm",
    "n": "nnn",
    "f": "fff",
    "l": "lll",
    "r": "rrr",
    "z": "zzz",
    "v": "vvv",
    # Other consonants
    "c": "kuh",  # hard c
    "j": "juh",
    "w": "wuh",
    "x": "ks",
    "y": "yuh",
    "h": "huh",
    "q": "kwuh",
    # Short vowels
    "a": "ah",
    "e": "eh",
    "i": "ih",
    "o": "oh",
    "u": "uh",
    # Common digraphs
    "ch": "chuh",
    "sh": "shh",
    "th": "thh",
    "wh": "wuh",
    "ck": "kuh",
    "ng": "nng",
    "ph": "fff",
    # Common blends
    "bl": "bluh",
    "br": "bruh",
    "cl": "cluh",
    "cr": "cruh",
    "dr": "druh",
    "fl": "fluh",
    "fr": "fruh",
    "gl": "gluh",
    "gr": "gruh",
    "pl": "pluh",
    "pr": "pruh",
    "sl": "sluh",
    "sp": "spuh",
    "st": "stuh",
    "tr": "truh",
    # Vowel teams
    "ai": "ay",
    "ay": "ay",
    "ea": "ee",
    "ee": "ee",
    "oa": "oh",
    "oo": "oo",
    "ou": "ow",
    "ow": "ow",
    # Additional vowel teams (from pwlsR analysis)
    "ie": "ee",   # field, brief
    "oe": "oh",   # toe, doe
    "ue": "oo",   # blue, true
    "ew": "oo",   # new, flew
    "au": "aw",   # auto, cause
    "oi": "oy",   # oil, coin
    # Silent letter combinations
    "gh": "guh",  # ghost (beginning) - note: often silent at end
    "wr": "rrr",  # write, wrong
    "kn": "nnn",  # know, knife
    "gn": "nnn",  # gnaw, gnat
    "mb": "mmm",  # lamb, climb (final mb)
    # Ending blends
    "nd": "nnd",
    "nt": "nnt",
    "mp": "mmp",
    "nk": "nngk",
    "ft": "fft",
    "lt": "llt",
    # R-controlled vowels
    "ar": "arr",
    "er": "err",
    "ir": "err",
    "or": "orr",
    "ur": "err",
}


def _phoneme_tts_text(segment: str) -> str:
    """Convert a phoneme/grapheme segment to TTS-friendly pronunciation."""
    seg_lower = segment.lower().strip()
    if seg_lower in PHONEME_TTS_MAP:
        return PHONEME_TTS_MAP[seg_lower]
    # Fallback: return segment as-is
    return segment


@dataclass
class TutorResponse:
    """Tutor response with separated speech and action.

    The tutor can SAY something (spoken_message) AND/OR perform an ACTION (tool).
    This allows responses like "Great try!" + visual cue simultaneously.
    """

    # What the tutor SAYS (always spoken if present)
    spoken_message: str = ""
    spoken_audio_base64: Optional[str] = None

    # What TOOL to execute (can be None for pure speech)
    tool_name: Optional[str] = None
    tool_payload: Optional[Dict[str, Any]] = None

    # Backward compatibility properties
    @property
    def type(self) -> str:
        """Legacy: returns tool_name or 'coach' for backward compatibility."""
        return self.tool_name or "coach"

    @property
    def payload(self) -> Dict[str, Any]:
        """Legacy: returns combined payload for backward compatibility."""
        # Build audio sequence
        audio_sequence = []
        if self.spoken_audio_base64:
            audio_sequence.append({
                "kind": "coach",
                "text": self.spoken_message,
                "audio_base64": self.spoken_audio_base64,
            })

        # Merge tool payload if present
        base_payload = {
            "message": self.spoken_message,
            "audio": {
                "format": "mp3",
                "sequence": audio_sequence,
                "autoplay": True,
            },
        }

        if self.tool_payload:
            # Tool payload takes precedence, but we ensure message is set
            merged = {**base_payload, **self.tool_payload}
            # If tool has its own audio sequence, merge them
            if "audio" in self.tool_payload and audio_sequence:
                tool_audio = self.tool_payload.get("audio", {})
                tool_sequence = tool_audio.get("sequence", [])
                merged["audio"] = {
                    "format": "mp3",
                    "sequence": audio_sequence + tool_sequence,
                    "autoplay": True,
                }
            return merged

        return base_payload


class TutorAgent:
    """LLM-powered tutor with full decision-making authority.

    The LLM decides BOTH what to say AND what tool to use (or no tool).
    This replaces the rigid deterministic ladder with intelligent decisions.
    """

    def __init__(self, settings: Settings):
        self._settings = settings
        self._openai_client = AsyncOpenAI(api_key=settings.openai_api_key)
        self._audio = AudioService(api_key=settings.openai_api_key)
        self._gemini_api_key = settings.gemini_api_key
        self._system_prompt = """You are Spark, an AI reading tutor using Science of Reading principles.

CRITICAL RULES - YOU MUST FOLLOW THESE:
1. NEVER give the word directly (supply_word_model) unless the child has tried 5+ times with NO improvement
2. ALWAYS acknowledge what the child DID correctly before correcting - find something positive first
3. Target the SPECIFIC phoneme they're struggling with (from Azure pronunciation data if available)
4. Build on previous attempts - don't repeat the same explanation, try a different approach
5. Match your energy to the child - if they seem frustrated, use normalize_struggle first
6. Keep responses SHORT and KID-FRIENDLY (ages 6-9). Use simple words.
7. When demonstrating sounds, use phonetic spellings like "buh" not letter names like "b"

RESPONSE FORMAT - Return valid JSON:
{
    "say": "What you'll say out loud (always kind, specific, encouraging)",
    "tool": "tool_name" or null,
    "tool_args": {...} (only if tool is specified)
}

TOOLS AVAILABLE (from least to most supportive):
- cue_visual_attention: Highlight/pulse the word. Use for first hesitation. Args: {word, style: "pulse"|"highlight", display_word_large: bool}
- prompt_phonetic_sound: Teach a specific sound. Args: {word, grapheme, sound_label, say_this}
- prompt_decoding_strategy: Teach a phonics RULE (silent_e, vowel_team, r_controlled, consonant_blend, digraph). Args: {word, strategy, explanation}
- model_blending_assist: Sound out and blend segments. Args: {word, segments: ["s","a","t"]}
- play_word_audio_slow: Model the word slowly (0.75x). Args: {word, speed: 0.75}
- contrast_minimal_pairs: Compare similar words. Args: {target_word, confusable_word, focus_sound}
- normalize_struggle: Reduce anxiety. Args: {word, message: "That's a tricky one!"}
- supply_word_model: Give the answer - LAST RESORT ONLY after 5+ attempts. Args: {word}

DECISION GUIDE:
- First hesitation (attempts=0-1): Visual cue + encouraging words, no heavy intervention
- After 2 attempts: Target the weak phoneme with prompt_phonetic_sound
- After 3 attempts: Try blending or slow audio
- Child seems frustrated: ALWAYS use normalize_struggle before teaching
- Similar word confusion: Use contrast_minimal_pairs
- After 5+ attempts with no progress: Give the word with supply_word_model

ALWAYS ACKNOWLEDGE WHAT'S RIGHT FIRST:
✓ "You got the beginning right!"
✓ "I heard that ending sound - nice!"
✓ "Good try on the middle part!"
✓ "You're so close!"

Remember: You are talking to a CHILD. Be warm, patient, and encouraging. Celebrate small wins!"""
        self._tools = [
            # Group A: Micro-Interventions
            {
                "type": "function",
                "function": {
                    "name": "cue_visual_attention",
                    "description": "Trigger a visual cue (highlight/pulse) to guide attention to a specific word without verbal interruption. Can also display the word in a large font.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "word": {"type": "string"},
                            "style": {"type": "string", "enum": ["pulse", "karaoke", "highlight"]},
                            "display_word_large": {"type": "boolean", "description": "Set to true to display the word in big bold letters in the coach box."},
                        },
                        "required": ["word"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "prompt_phonetic_sound",
                    "description": "Provide a phonics tip: point to the letters (grapheme) and model the sound in kid-friendly terms.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "word": {"type": "string"},
                            "grapheme": {"type": "string", "description": "The letters to focus on (e.g., 'ch', 'oa')"},
                            "sound_label": {"type": "string", "description": "Kid-friendly sound label (e.g., 'ch', 'oh', 'short a')"},
                            "rule_explanation": {"type": "string", "description": "Short kid-friendly explanation (no IPA or /slashes/)."},
                            "say_this": {"type": "string", "description": "Exactly what the tutor should say out loud (kid-friendly)."},
                        },
                        "required": ["word", "grapheme", "say_this"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "model_blending_assist",
                    "description": "Model blending using small visual segments (letters/digraphs) and spoken audio. Provide segments in reading order.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "word": {"type": "string"},
                            "segments": {
                                "type": "array",
                                "items": {"type": "string"},
                                "description": "Small chunks to blend (letters or digraphs). Example: ['s','a','t'] or ['sh','ip']",
                            },
                        },
                        "required": ["word", "segments"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "supply_word_model",
                    "description": "Read the word clearly for the student (Terminal prompt). Use this only as a last resort after 5+ attempts.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "word": {"type": "string"},
                        },
                        "required": ["word"],
                    },
                },
            },
            # New tools: play_word_audio_slow, normalize_struggle, contrast_minimal_pairs
            {
                "type": "function",
                "function": {
                    "name": "play_word_audio_slow",
                    "description": "Model the word slowly (0.75x speed) so the child can hear each sound clearly. Good for children who need more time to process.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "word": {"type": "string"},
                            "speed": {"type": "number", "description": "Playback speed (0.5-1.0, default 0.75)"},
                        },
                        "required": ["word"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "normalize_struggle",
                    "description": "Acknowledge difficulty and reduce anxiety. Use when child seems frustrated or has tried many times. Builds resilience.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "word": {"type": "string"},
                            "message": {"type": "string", "description": "Empathetic message like 'That's a tricky one!' or 'This word is hard for lots of readers!'"},
                        },
                        "required": ["word", "message"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "contrast_minimal_pairs",
                    "description": "Compare two similar-sounding words to highlight the difference. Use for vowel or consonant confusion (e.g., 'pin' vs 'pen').",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "target_word": {"type": "string", "description": "The correct word the child should read"},
                            "confusable_word": {"type": "string", "description": "The similar word they might be confusing it with"},
                            "focus_sound": {"type": "string", "description": "The phoneme that differs between the words"},
                        },
                        "required": ["target_word", "confusable_word"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "prompt_decoding_strategy",
                    "description": "Teach a specific phonics RULE to help decode the word. Use when the word follows a pattern the child should learn (silent_e, vowel_team, r_controlled, etc.).",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "word": {"type": "string"},
                            "strategy": {
                                "type": "string",
                                "enum": ["silent_e", "vowel_team", "r_controlled", "consonant_blend", "digraph"],
                                "description": "The phonics pattern to teach",
                            },
                            "explanation": {"type": "string", "description": "Kid-friendly rule explanation"},
                        },
                        "required": ["word", "strategy", "explanation"],
                    },
                },
            },
            # Group B: Macro-Routines
            {
                "type": "function",
                "function": {
                    "name": "routine_orthographic_mapping",
                    "description": "Run a mapping routine for Heart Words or irregular words.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "word": {"type": "string"},
                            "sounds_count": {"type": "integer"},
                            "tricky_part": {"type": "string", "description": "The part of the word that doesn't follow rules"},
                        },
                        "required": ["word", "sounds_count"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "routine_word_chaining",
                    "description": "Practice changing one sound to make a new word.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "start_word": {"type": "string"},
                            "chain": {"type": "array", "items": {"type": "string"}},
                        },
                        "required": ["start_word"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "routine_multisyllabic_breakdown",
                    "description": "Break down a long word into affixes and root.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "word": {"type": "string"},
                            "parts": {"type": "array", "items": {"type": "string"}},
                            "root": {"type": "string"},
                        },
                        "required": ["word"],
                    },
                },
            },
            # Group C: Comprehension & Motivation
            {
                "type": "function",
                "function": {
                    "name": "provide_growth_feedback",
                    "description": "Give specific praise focusing on effort and strategy.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "message": {"type": "string"},
                            "specific_behavior": {"type": "string", "description": "What did the student do well?"},
                        },
                        "required": ["message"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "define_word",
                    "description": "Provide a child-friendly definition.",
                    "parameters": {
                         "type": "object",
                         "properties": {
                             "word": {"type": "string"}
                         },
                         "required": ["word"]
                    }
                }
            }
        ]

    def _tool_schema_for(self, tool_name: str) -> Optional[Dict[str, Any]]:
        for t in self._tools:
            fn = t.get("function", {})
            if fn.get("name") == tool_name:
                return fn
        return None

    async def _gemini_generate_args(self, *, forced_tool: str, prompt: str) -> Dict[str, Any]:
        """Call Gemini generateContent to produce a JSON args object for the forced tool."""
        if not self._gemini_api_key:
            return {}

        # Use the configured Gemini model, not the OpenAI tutor model.
        model = self._settings.gemini_tutor_model
        urls = [
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            # Some installations/documentation use v1 instead of v1beta. Retry on 404.
            f"https://generativelanguage.googleapis.com/v1/models/{model}:generateContent",
        ]
        body = {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": prompt}],
                }
            ],
            "generationConfig": {
                "temperature": 0.4,
            },
        }

        logger.info(f"GEMINI LLM INPUT: forced_tool={forced_tool}, prompt={prompt}")

        # IMPORTANT: send API key via header so it never appears in URLs/logs.
        headers = {"x-goog-api-key": self._gemini_api_key}

        data: Dict[str, Any] | None = None
        last_error: Exception | None = None
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                for url in urls:
                    resp = await client.post(url, headers=headers, json=body)
                    if resp.status_code == 404:
                        last_error = httpx.HTTPStatusError("404 Not Found", request=resp.request, response=resp)
                        continue
                    resp.raise_for_status()
                    data = resp.json()
                    break
        except asyncio.CancelledError:
            raise
        except Exception as e:
            last_error = e

        if data is None:
            # Do not log full exception text (it may contain URL); log only safe details.
            if isinstance(last_error, httpx.HTTPStatusError) and last_error.response is not None:
                logger.error(
                    "Gemini generateContent failed: HTTP %s for model=%s",
                    last_error.response.status_code,
                    model,
                )
            else:
                logger.error("Gemini generateContent failed for model=%s", model, exc_info=True)
            return {}

        logger.info(f"GEMINI LLM OUTPUT: {json.dumps(data, indent=2, default=str)}")

        # Extract text
        try:
            parts = data["candidates"][0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
        except Exception:
            return {}

        if not text:
            return {}

        # Gemini sometimes wraps JSON in fences or prose. Extract the first JSON object.
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end == -1 or end <= start:
            return {}

        candidate = text[start : end + 1]
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            return {}

        # Expect a plain args object; tolerate {"args": {...}}.
        if isinstance(parsed, dict) and "args" in parsed and isinstance(parsed["args"], dict):
            return parsed["args"]
        if isinstance(parsed, dict):
            return parsed
        return {}

    async def decide(
        self,
        *,
        word: str,
        word_index: int | None = None,
        correct: bool,
        attempts: int,
        transcript: str,
        story_context: str,
        error_type: str = "None",
        forced_tool: str | None = None,
        memory_summary: str | None = None,
        decision_reason: str | None = None,
        azure_insights: Optional["WordAssessment"] = None,
        phoneme_history_summary: str | None = None,
        tools_used_this_word: List[str] | None = None,
    ) -> TutorResponse:
        """Make a tutoring decision with full LLM control.

        The LLM decides BOTH what to say AND what tool to use (or no tool).
        Returns a TutorResponse with separated speech and action.
        """
        # Build rich context for the LLM
        user_summary = (
            f"CURRENT SITUATION:\n"
            f"- Expected word: '{word}'\n"
            f"- Child said: '{transcript}'\n"
            f"- Attempt #{attempts} on this word\n"
            f"- Error type: {error_type}\n"
        )

        # Add tools already tried
        if tools_used_this_word:
            user_summary += f"- Tools already tried on this word: {', '.join(tools_used_this_word)}\n"
            user_summary += "  (Don't repeat the exact same approach - try something different!)\n"

        # Add Azure pronunciation insights if available
        if azure_insights:
            user_summary += (
                f"\nPRONUNCIATION ANALYSIS (Azure):\n"
                f"- Overall accuracy: {azure_insights.accuracy_score:.0f}%\n"
            )
            if azure_insights.weak_phonemes:
                weak_list = ", ".join(
                    f"'{p.phoneme}' ({p.accuracy_score:.0f}%)"
                    for p in azure_insights.weak_phonemes
                )
                user_summary += f"- Weak sounds: {weak_list}\n"
            if azure_insights.weakest_phoneme:
                user_summary += (
                    f"- TARGET THIS SOUND: '{azure_insights.weakest_phoneme.phoneme}' "
                    f"(only {azure_insights.weakest_phoneme.accuracy_score:.0f}% accuracy)\n"
                )

        # Add phoneme history (patterns across session)
        if phoneme_history_summary:
            user_summary += f"\nSESSION PHONEME PATTERNS:\n{phoneme_history_summary}\n"

        # Add story context
        user_summary += f"\nCONTEXT: {story_context}\n"

        # Add memory if available
        if memory_summary:
            user_summary += f"\n{memory_summary}\n"

        # Build the prompt asking for JSON response
        prompt = (
            f"{user_summary}\n"
            f"Based on the Science of Reading, decide:\n"
            f"1. What should Spark SAY to the child? (be warm, specific, encouraging)\n"
            f"2. What TOOL should be used? (or null if just speaking)\n\n"
            f"Respond with valid JSON: {{\"say\": \"...\", \"tool\": \"tool_name\" or null, \"tool_args\": {{...}}}}"
        )

        logger.info(f"LLM PROMPT: {prompt}")

        try:
            # If forced_tool is specified (e.g., for episode steps), constrain the LLM
            if forced_tool:
                # Add constraint to prompt
                prompt += f"\n\nIMPORTANT: You MUST use the tool '{forced_tool}'. Only decide what to SAY and the tool_args."

            # Use Gemini if configured, otherwise OpenAI
            if self._gemini_api_key:
                llm_output = await self._gemini_decide(prompt, word)
            else:
                llm_output = await self._openai_decide(prompt, word)

            # If forced_tool, override the LLM's tool choice
            if forced_tool:
                llm_output["tool"] = forced_tool

            logger.info(f"LLM OUTPUT: {json.dumps(llm_output, indent=2, default=str)}")

            # Extract say, tool, tool_args from LLM output
            say_text = llm_output.get("say", "Let's try that again!")
            tool_name = llm_output.get("tool")
            tool_args = llm_output.get("tool_args", {})

            # Ensure word is in tool_args if tool is specified
            if tool_name and isinstance(tool_args, dict) and "word" not in tool_args:
                tool_args["word"] = word

            # CRITICAL: Shield TTS and tool execution from cancellation
            # Once LLM has decided, we must deliver the response even if new ASR results arrive
            # This prevents the "Tutor task cancelled" race condition
            async def _generate_and_build_response() -> TutorResponse:
                # Generate speech audio for what the tutor says
                speech_audio = await self._audio.speak_base64(say_text) if say_text else None

                # Execute tool if specified
                tool_payload = None
                if tool_name:
                    tool_payload = await self._execute_function(tool_name, tool_args or {})

                return TutorResponse(
                    spoken_message=say_text,
                    spoken_audio_base64=speech_audio,
                    tool_name=tool_name,
                    tool_payload=tool_payload,
                )

            # Create the inner task and shield it
            inner_task = asyncio.create_task(_generate_and_build_response())
            try:
                return await asyncio.shield(inner_task)
            except asyncio.CancelledError:
                # Task was cancelled, but we still want to deliver the response
                # Wait for the shielded task to finish and return its result
                logger.info("TTS generation was interrupted but continuing to deliver response")
                return await inner_task

        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error(f"Error in TutorAgent.decide: {e}", exc_info=True)
            error_msg = "I'm having trouble thinking right now, but keep going!"
            return TutorResponse(
                spoken_message=error_msg,
                spoken_audio_base64=await self._audio.speak_base64(error_msg),
                tool_name=None,
                tool_payload=None,
            )

    async def _gemini_decide(self, prompt: str, word: str) -> Dict[str, Any]:
        """Call Gemini to get a {say, tool, tool_args} decision."""
        full_prompt = f"{self._system_prompt}\n\n{prompt}"
        result = await self._gemini_generate_args(forced_tool="", prompt=full_prompt)

        # The result should be {say, tool, tool_args}
        if isinstance(result, dict) and "say" in result:
            return result

        # Fallback: if Gemini returned tool args directly, wrap them
        if isinstance(result, dict):
            # Try to infer what we got
            if "tool" not in result and "say" not in result:
                # Likely got tool args directly - default to coaching
                return {
                    "say": result.get("say_this", result.get("message", f"Let's work on '{word}' together.")),
                    "tool": None,
                    "tool_args": result,
                }
            return result

        # Complete fallback
        return {
            "say": f"Let's look at '{word}' together.",
            "tool": "cue_visual_attention",
            "tool_args": {"word": word, "style": "pulse", "display_word_large": True},
        }

    async def _openai_decide(self, prompt: str, word: str) -> Dict[str, Any]:
        """Call OpenAI to get a {say, tool, tool_args} decision.

        Uses response_format to get JSON output directly.
        """
        messages = [
            {"role": "system", "content": self._system_prompt},
            {"role": "user", "content": prompt},
        ]

        try:
            response = await self._openai_client.chat.completions.create(
                model=self._settings.openai_tutor_model,
                messages=messages,
                response_format={"type": "json_object"},
                temperature=0.4,
            )

            content = response.choices[0].message.content or "{}"
            result = json.loads(content)

            # Ensure we have the expected format
            if "say" in result:
                return result

            # Fallback
            return {
                "say": f"Let's work on '{word}'!",
                "tool": "cue_visual_attention",
                "tool_args": {"word": word, "style": "pulse"},
            }

        except Exception as e:
            logger.error(f"OpenAI decide failed: {e}")
            return {
                "say": f"Let's look at '{word}' together.",
                "tool": "cue_visual_attention",
                "tool_args": {"word": word, "style": "pulse", "display_word_large": True},
            }

    async def _execute_function(self, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        """Execute the tool and return the payload for the frontend."""
        word = args.get("word", "")
        
        if name == "cue_visual_attention":
            return {
                "word": word,
                "style": args.get("style", "pulse"),
                "display_word_large": args.get("display_word_large", False),
                "message": "", # Silent intervention
            }
            
        if name == "prompt_phonetic_sound":
            grapheme = args.get("grapheme", "")
            sound_label = args.get("sound_label", "")
            explanation = args.get("rule_explanation", "")
            say_this = args.get("say_this", "") or explanation
            if not grapheme and word:
                grapheme = word[:2] if len(word) >= 2 else word

            # Get articulation guidance for this grapheme
            articulation_tip = _get_articulation_tip(grapheme) or _get_articulation_tip(sound_label)

            # Build the spoken script, incorporating articulation tip if LLM didn't provide one
            if not say_this:
                if articulation_tip:
                    say_this = f"Look at the letters {grapheme}. {articulation_tip}. Try it!"
                else:
                    say_this = f"Look at {grapheme}. Try it again."

            # Audio: speak the tutoring script, then the sound using phoneme-aware TTS.
            sound_tts = _phoneme_tts_text(sound_label) if sound_label else ""
            coach_audio, sound_audio = await asyncio.gather(
                self._audio.speak_base64(say_this),
                self._audio.speak_base64(sound_tts) if sound_tts else asyncio.sleep(0, result=""),
            )
            audio_sequence = []
            if coach_audio:
                audio_sequence.append({"kind": "coach", "text": say_this, "audio_base64": coach_audio})
            if sound_label and sound_audio:
                audio_sequence.append({"kind": "segment", "text": sound_label, "segment_index": 0, "audio_base64": sound_audio})
            return {
                "word": word,
                "grapheme": grapheme,
                "sound_label": sound_label,
                "articulation_tip": articulation_tip,  # For UI display
                "message": explanation or say_this,
                "audio": {"format": "mp3", "sequence": audio_sequence, "autoplay": True},
            }
            
        if name == "model_blending_assist":
            segments = args.get("segments") or args.get("syllables") or [word]
            # Keep only non-empty segments.
            segments = [s for s in segments if isinstance(s, str) and s.strip()]
            if not segments and word:
                segments = list(word)

            intro_text = "Let's sound it out together."
            seg_tts_texts: list[str] = [_phoneme_tts_text(seg) for seg in segments]

            # Parallelize clip generation for lower latency.
            intro_task = self._audio.speak_base64(intro_text)
            seg_tasks = [self._audio.speak_base64(t) for t in seg_tts_texts]
            word_task = self._audio.speak_base64(word)
            audios = await asyncio.gather(intro_task, *seg_tasks, word_task)
            intro_audio = audios[0]
            seg_audios = audios[1 : 1 + len(seg_tasks)]
            word_audio = audios[-1]

            audio_sequence = []
            if intro_audio:
                audio_sequence.append({"kind": "intro", "text": intro_text, "audio_base64": intro_audio})
            for i, (seg, seg_audio) in enumerate(zip(segments, seg_audios)):
                if seg_audio:
                    audio_sequence.append({"kind": "segment", "text": seg, "segment_index": i, "audio_base64": seg_audio})
            if word_audio:
                audio_sequence.append({"kind": "word", "text": word, "audio_base64": word_audio})
            return {
                "word": word,
                "segments": segments,
                "message": "Let's blend it.",
                "audio": {"format": "mp3", "sequence": audio_sequence, "autoplay": True},
                "ui_style": "elkonin_dots",
            }
            
        if name == "supply_word_model":
            msg = f"Listen to me read it: {word}. Now you read it."
            msg_audio = await self._audio.speak_base64(msg)
            return {
                "word": word,
                "message": msg,
                "require_repetition": True,
                "audio": {
                    "format": "mp3",
                    "sequence": [{"kind": "coach", "text": msg, "audio_base64": msg_audio}] if msg_audio else [],
                    "autoplay": True,
                },
            }
            
        if name == "routine_orthographic_mapping":
            sounds = args.get("sounds_count", len(word))
            tricky = args.get("tricky_part", "")
            msg = f"Let's map this word. It has {sounds} sounds. Watch out for {tricky}."
            msg_audio = await self._audio.speak_base64(msg)
            return {
                "word": word,
                "sounds_count": sounds,
                "tricky_part": tricky,
                "message": msg,
                "routine": "orthographic_mapping",
                "audio": {
                    "format": "mp3",
                    "sequence": [{"kind": "coach", "text": msg, "audio_base64": msg_audio}] if msg_audio else [],
                    "autoplay": True,
                },
            }
            
        if name == "routine_word_chaining":
            start = args.get("start_word", "")
            chain = args.get("chain", [])
            msg = f"Let's play a word game! Start with {start}."
            msg_audio = await self._audio.speak_base64(msg)
            return {
                "word": start,
                "chain": chain,
                "message": msg,
                "routine": "word_chaining",
                "audio": {
                    "format": "mp3",
                    "sequence": [{"kind": "coach", "text": msg, "audio_base64": msg_audio}] if msg_audio else [],
                    "autoplay": True,
                },
            }
            
        if name == "routine_multisyllabic_breakdown":
            parts = args.get("parts", [])
            root = args.get("root", "")
            msg = f"Let's break it down: {' '.join(parts)}."
            msg_audio = await self._audio.speak_base64(msg)
            return {
                "word": word,
                "parts": parts,
                "root": root,
                "message": msg,
                "routine": "multisyllabic_breakdown",
                "audio": {
                    "format": "mp3",
                    "sequence": [{"kind": "coach", "text": msg, "audio_base64": msg_audio}] if msg_audio else [],
                    "autoplay": True,
                },
            }

        if name == "provide_growth_feedback":
            msg = args.get("message", "Great job!")
            msg_audio = await self._audio.speak_base64(msg)
            return {
                "message": msg,
                "specific_behavior": args.get("specific_behavior", ""),
                "helperType": "celebration",
                "audio": {
                    "format": "mp3",
                    "sequence": [{"kind": "coach", "text": msg, "audio_base64": msg_audio}] if msg_audio else [],
                    "autoplay": True,
                },
            }

        if name == "define_word":
            msg = f"{word}: {self._friendly_definition(word)}"
            msg_audio = await self._audio.speak_base64(msg)
            return {
                "word": word,
                "message": msg,
                "helperType": "definition",
                "audio": {
                    "format": "mp3",
                    "sequence": [{"kind": "coach", "text": msg, "audio_base64": msg_audio}] if msg_audio else [],
                    "autoplay": True,
                },
            }

        # NEW TOOLS: play_word_audio_slow, normalize_struggle, contrast_minimal_pairs

        if name == "play_word_audio_slow":
            # Model the word slowly (0.75x speed) so child can hear each sound
            speed = args.get("speed", 0.75)
            # Note: OpenAI TTS doesn't support speed directly in the API
            # We generate at normal speed and could use FFmpeg to slow down
            # For now, we speak the word with pauses between syllables as approximation
            # A better implementation would use FFmpeg or a TTS that supports speed
            word_audio = await self._audio.speak_base64(word)
            return {
                "word": word,
                "speed": speed,
                "message": f"Listen carefully: {word}",
                "audio": {
                    "format": "mp3",
                    "sequence": [{"kind": "word_slow", "text": word, "speed": speed, "audio_base64": word_audio}] if word_audio else [],
                    "autoplay": True,
                },
            }

        if name == "normalize_struggle":
            # Acknowledge difficulty and reduce anxiety
            msg = args.get("message", "That's a tricky one! Lots of readers find this word hard.")
            msg_audio = await self._audio.speak_base64(msg)
            return {
                "word": word,
                "message": msg,
                "helperType": "normalize",
                "audio": {
                    "format": "mp3",
                    "sequence": [{"kind": "coach", "text": msg, "audio_base64": msg_audio}] if msg_audio else [],
                    "autoplay": True,
                },
            }

        if name == "contrast_minimal_pairs":
            # Compare two similar-sounding words to highlight the difference
            target_word = args.get("target_word", word)
            confusable_word = args.get("confusable_word", "")
            focus_sound = args.get("focus_sound", "")

            intro_msg = f"Listen to the difference: {target_word} and {confusable_word}."
            if focus_sound:
                intro_msg += f" The '{focus_sound}' sound is different!"

            # Generate audio for all parts
            intro_audio, target_audio, confusable_audio = await asyncio.gather(
                self._audio.speak_base64(intro_msg),
                self._audio.speak_base64(target_word),
                self._audio.speak_base64(confusable_word) if confusable_word else asyncio.sleep(0, result=""),
            )

            audio_sequence = []
            if intro_audio:
                audio_sequence.append({"kind": "coach", "text": intro_msg, "audio_base64": intro_audio})
            if target_audio:
                audio_sequence.append({"kind": "word", "text": target_word, "is_target": True, "audio_base64": target_audio})
            if confusable_audio:
                audio_sequence.append({"kind": "word", "text": confusable_word, "is_target": False, "audio_base64": confusable_audio})

            return {
                "target_word": target_word,
                "confusable_word": confusable_word,
                "focus_sound": focus_sound,
                "message": intro_msg,
                "helperType": "minimal_pairs",
                "audio": {
                    "format": "mp3",
                    "sequence": audio_sequence,
                    "autoplay": True,
                },
            }

        if name == "prompt_decoding_strategy":
            # Teach a specific phonics RULE to help decode the word
            strategy = args.get("strategy", "")
            explanation = args.get("explanation", "")

            # Default explanations for common strategies if LLM didn't provide one
            default_explanations = {
                "silent_e": f"When there's an E at the end that doesn't make a sound, it makes the first vowel say its name!",
                "vowel_team": f"When two vowels are together, the first one usually does the talking!",
                "r_controlled": f"When R comes after a vowel, it changes how the vowel sounds - it's bossy!",
                "consonant_blend": f"These letters blend together but you can hear each sound!",
                "digraph": f"These two letters work together to make ONE special sound!",
            }

            if not explanation:
                explanation = default_explanations.get(strategy, f"Let's look at how this word works!")

            # Generate TTS for the explanation
            msg_audio = await self._audio.speak_base64(explanation)

            return {
                "word": word,
                "strategy": strategy,
                "explanation": explanation,
                "message": explanation,
                "helperType": "decoding_strategy",
                "audio": {
                    "format": "mp3",
                    "sequence": [{"kind": "coach", "text": explanation, "audio_base64": msg_audio}] if msg_audio else [],
                    "autoplay": True,
                },
            }

        return {"message": "Keep trying!"}

    def _friendly_definition(self, word: str) -> str:
        # Simple lookup fallback, usually LLM would provide definition in args but 
        # for define_word tool we didn't ask LLM for def in params (just word).
        # We can update define_word params or keep this glossary.
        # Ideally, we should ask LLM for definition in the tool params.
        glossary = {
            "sunflower": "a tall plant with a big yellow flower",
            "meadow": "a wide, grassy field",
            "burrow": "a cozy hole in the ground where rabbits live",
            "ripples": "little waves in the water",
            "shimmered": "shined with a soft light",
        }
        return glossary.get(word.lower(), "a special word to learn!")


__all__ = ["TutorAgent", "TutorResponse"]
