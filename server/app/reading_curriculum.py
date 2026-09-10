"""Versioned starter-practice specification, pending educator review.

These constraints support a small local pilot; they are not a complete phonics
curriculum, a placement assessment, or evidence of skill mastery.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any, Literal

VERSION = "starter-practice-v1.1-draft"
REVIEW_STATUS = "awaiting_educator_review"
TopicId = Literal["pets", "home", "outdoors"]
SkillId = Literal["short_a", "short_vowels", "sh_digraph"]
TOPICS = {"pets": "Animal friends", "home": "At home", "outdoors": "Outdoors"}


@dataclass(frozen=True)
class StarterText:
    title: str
    content: str
    targets: tuple[str, ...]
    question: str
    choices: tuple[str, str, str]
    answer: int
    evidence: str


@dataclass(frozen=True)
class PracticeSkill:
    id: SkillId
    label: str
    parent_description: str
    prerequisites: str
    texts: dict[TopicId, StarterText]


SKILLS: dict[SkillId, PracticeSkill] = {
    "short_a": PracticeSkill(
        "short_a",
        "Short a words",
        "Blend short words such as cat, sat and mat.",
        "Some letter-sound knowledge; an adult can introduce the listed support words.",
        {
            "pets": StarterText(
                "Cat on a Mat",
                "A cat sat on a mat. The cat is on the mat.",
                ("cat", "sat", "mat"),
                "What did the cat sit on?",
                ("a mat", "a cap", "a map"),
                0,
                "A cat sat on a mat.",
            ),
            "home": StarterText(
                "A Cat and a Cap",
                "A cat is on a mat. A cap is on the mat.",
                ("cap", "cat", "mat"),
                "What is on the mat with the cat?",
                ("a cap", "a map", "the sun"),
                0,
                "A cap is on the mat.",
            ),
            "outdoors": StarterText(
                "At a Van",
                "A man ran. The man is at a van. The man is in the van.",
                ("man", "ran", "van"),
                "What is the man in?",
                ("the van", "a shop", "a bed"),
                0,
                "The man is in the van.",
            ),
        },
    ),
    "short_vowels": PracticeSkill(
        "short_vowels",
        "More short vowels",
        "Practice short vowel words such as dog, log and hop.",
        "Comfort blending simple consonant-vowel-consonant words; no ability is inferred from imports.",
        {
            "pets": StarterText(
                "Dog on a Log",
                "The dog is on a log. The dog can hop. Hop, dog!",
                ("dog", "log", "hop"),
                "What can the dog do?",
                ("hop", "sing", "read"),
                0,
                "The dog can hop.",
            ),
            "home": StarterText(
                "A Red Bed",
                "The red bed is for a pet. The pet is on the bed.",
                ("red", "bed", "pet"),
                "What color is the bed?",
                ("blue", "red", "green"),
                1,
                "The red bed is for a pet.",
            ),
            "outdoors": StarterText(
                "In the Sun",
                "The bug is on a log. The log is in the sun.",
                ("bug", "log", "sun"),
                "Where is the bug?",
                ("in a bed", "on a mat", "on a log"),
                2,
                "The bug is on a log.",
            ),
        },
    ),
    "sh_digraph": PracticeSkill(
        "sh_digraph",
        "The sh sound",
        "Notice two letters working together in ship, shop and shut.",
        "Comfort with simple short-vowel words; an adult introduces the sh spelling.",
        {
            "pets": StarterText(
                "Fish at the Shop",
                "The fish is at the shop. The shop is for fish.",
                ("fish", "shop"),
                "What is the shop for?",
                ("fish", "ship", "shell"),
                0,
                "The shop is for fish.",
            ),
            "home": StarterText(
                "A Shell in a Dish",
                "A shell is in a dish. The dish is for the shell.",
                ("shell", "dish"),
                "Where is the shell?",
                ("in a shop", "in a dish", "in a ship"),
                1,
                "A shell is in a dish.",
            ),
            "outdoors": StarterText(
                "A Shell",
                "The shop is shut. A shell is in the shop.",
                ("shell", "shop", "shut"),
                "Where is the shell?",
                ("in a ship", "in a dish", "in the shop"),
                2,
                "A shell is in the shop.",
            ),
        },
    ),
}

# Explicit support words are introduced as needed, not recorded as already known.
SUPPORT_WORDS = frozenset({"a", "the", "on", "is", "can", "for", "in", "at"})
TOKEN = re.compile(r"[A-Za-z]+(?:['’-][A-Za-z]+)*|\d+")


@dataclass(frozen=True)
class StoryPlan:
    version: str
    review_status: str
    skill_id: SkillId
    topic: TopicId
    familiar_words: tuple[str, ...]
    target_words: tuple[str, ...]
    support_words: tuple[str, ...]
    max_new_words: int
    min_length: int
    max_length: int
    target_length: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def make_story_plan(
    familiar: list[str],
    skill_id: SkillId = "short_a",
    topic: TopicId = "pets",
    *,
    target_length: int = 30,
    max_new_words: int = 3,
) -> StoryPlan:
    if skill_id not in SKILLS or topic not in TOPICS:
        raise ValueError("Unknown practice skill or topic")
    if not 1 <= max_new_words <= 5 or not 15 <= target_length <= 80:
        raise ValueError("Unsupported starter-practice budget")
    from .word_bank import normalize_word_list

    known = tuple(sorted(set(normalize_word_list(familiar))))
    targets = SKILLS[skill_id].texts[topic].targets
    return StoryPlan(
        VERSION,
        REVIEW_STATUS,
        skill_id,
        topic,
        known,
        targets,
        tuple(sorted(SUPPORT_WORDS)),
        max_new_words,
        8,
        target_length + 20,
        target_length,
    )


def validate_planned_text(content: str, plan: StoryPlan) -> list[str]:
    """Validate actual text, not the provider's claimed vocabulary or level."""
    tokens = [token.lower().replace("’", "'") for token in TOKEN.findall(content)]
    words = set(tokens)
    allowed = (
        set(plan.familiar_words) | set(plan.target_words) | set(plan.support_words)
    )
    issues = []
    if not plan.min_length <= len(tokens) <= plan.max_length:
        issues.append("length")
    if words - allowed:
        issues.append("unplanned_vocabulary")
    actual_new = words - set(plan.familiar_words) - set(plan.support_words)
    if len(actual_new) > plan.max_new_words:
        issues.append("new_word_budget")
    if not words.intersection(plan.target_words):
        issues.append("missing_target_practice")
    if len(re.findall(r"[.!?](?:\s|$)", content.strip())) < 2:
        issues.append("connected_sentences")
    return issues


def starter_for_plan(plan: StoryPlan) -> StarterText:
    text = SKILLS[plan.skill_id].texts[plan.topic]
    if validate_planned_text(text.content, plan):
        raise ValueError(
            "Starter text does not fit this plan; do not bypass its constraints"
        )
    return text


def public_catalog() -> dict[str, Any]:
    return {
        "version": VERSION,
        "review_status": REVIEW_STATUS,
        "topics": [{"id": key, "label": label} for key, label in TOPICS.items()],
        "skills": [
            {
                "id": skill.id,
                "label": skill.label,
                "description": skill.parent_description,
                "prerequisites": skill.prerequisites,
            }
            for skill in SKILLS.values()
        ],
    }
