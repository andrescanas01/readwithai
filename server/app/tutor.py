"""LLM-powered tutor logic with function calling."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Dict

from openai import AsyncOpenAI

from .config import Settings


@dataclass
class TutorResponse:
    type: str
    payload: Dict[str, Any]


class TutorAgent:
    """Wraps an OpenAI chat model to deliver coaching and helper calls."""

    def __init__(self, settings: Settings):
        self._settings = settings
        self._client = AsyncOpenAI(api_key=settings.openai_api_key)
        self._system_prompt = (
            "You are Spark, a playful reading guide. Encourage growth mindset, celebrate progress, "
            "and coach gently. Use age-appropriate language for 6-9 year olds."
        )
        self._tools = [
            {
                "type": "function",
                "function": {
                    "name": "pronounce_word",
                    "description": "Provide a phonetic pronunciation tip for a word.",
                    "parameters": {
                        "type": "object",
                        "properties": {"word": {"type": "string"}},
                        "required": ["word"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "define_word",
                    "description": "Give a short, friendly definition for a word.",
                    "parameters": {
                        "type": "object",
                        "properties": {"word": {"type": "string"}},
                        "required": ["word"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "phonetic_breakdown",
                    "description": "Break the word into syllables or phonemes for easier reading.",
                    "parameters": {
                        "type": "object",
                        "properties": {"word": {"type": "string"}},
                        "required": ["word"],
                    },
                },
            },
        ]

    async def decide(
        self,
        *,
        word: str,
        correct: bool,
        attempts: int,
        transcript: str,
        story_context: str,
    ) -> TutorResponse:
        user_summary = (
            f"The learner attempted '{word}'. They said '{transcript}'. This was "
            f"{'correct' if correct else 'incorrect'} on attempt {attempts}."
        )
        messages = [
            {"role": "system", "content": self._system_prompt},
            {
                "role": "user",
                "content": user_summary
                + " Provide encouragement and decide if a helper function should be called.",
            },
            {
                "role": "user",
                "content": f"Story context: {story_context}",
            },
        ]

        response = await self._client.chat.completions.create(
            model=self._settings.tutor_model,
            messages=messages,
            tools=self._tools,
            tool_choice="auto",
            temperature=0.6,
        )

        choice = response.choices[0]
        message = choice.message
        if message.tool_calls:
            tool_call = message.tool_calls[0]
            name = tool_call.function.name
            args = json.loads(tool_call.function.arguments or "{}")
            payload = await self._execute_function(name, args)
            return TutorResponse(type=name, payload=payload)
        return TutorResponse(
            type="coach",
            payload={"message": message.content or "Great work! Let's keep reading."},
        )

    async def _execute_function(self, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        word = args.get("word", "")
        if name == "pronounce_word":
            return {
                "message": f"Listen closely: {word} sounds like "
                f"{'-'.join(word.lower()) if word else 'the word spelled out'}.",
            }
        if name == "define_word":
            return {"message": f"{word.capitalize()} means {self._friendly_definition(word)}"}
        if name == "phonetic_breakdown":
            return {
                "message": f"Let's clap it out: {' '.join(self._chunk_word(word))}",
            }
        return {"message": "Keep trying, you can do it!"}

    def _friendly_definition(self, word: str) -> str:
        glossary = {
            "sunflower": "a tall plant with a big yellow flower that looks like the sun",
            "meadow": "a wide, grassy field full of flowers",
            "burrow": "a cozy tunnel in the ground where animals live",
        }
        return glossary.get(word.lower(), "something special you can learn more about")

    def _chunk_word(self, word: str) -> list[str]:
        if not word:
            return [""]
        vowels = "aeiou"
        chunks: list[str] = []
        current = ""
        for char in word:
            current += char
            if char.lower() in vowels:
                chunks.append(current)
                current = ""
        if current:
            chunks.append(current)
        return chunks


__all__ = ["TutorAgent", "TutorResponse"]
